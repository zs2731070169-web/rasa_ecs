import asyncio
import logging
import os
import re
from concurrent.futures.thread import ThreadPoolExecutor
from typing import Text, Any, LiteralString, List

import dotenv
import jieba
from langchain_community.chains.graph_qa.cypher import Schema, extract_cypher
from langchain_community.chains.graph_qa.cypher_utils import CypherQueryCorrector
from langchain_community.chat_models.tongyi import ChatTongyi
from langchain_community.graphs.neo4j_graph import Neo4jGraph
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.prompts import ChatPromptTemplate, SystemMessagePromptTemplate, HumanMessagePromptTemplate
from langchain_openai import ChatOpenAI
from neo4j import GraphDatabase
from neo4j.exceptions import CypherSyntaxError
from neo4j_graphrag.retrievers import HybridRetriever
from pydantic import BaseModel, Field
from rasa.core.information_retrieval import InformationRetrieval, SearchResultList
from rasa.utils.endpoints import EndpointConfig
from sentence_transformers import SentenceTransformer

logger = logging.getLogger("retrieval")
logger.setLevel(logging.INFO)
formater = logging.Formatter("[%(levelname)s]%(asctime)s: %(message)s")
handler = logging.StreamHandler()
handler.setFormatter(formater)
logger.addHandler(handler)


def get_chat_history(tracker_state: dict[str, Any], user_id) -> list[Any] | LiteralString:
    """
    获取聊天历史
    :param tracker_state:
    :param user_id:
    :return:
    """
    chat_history = []

    if not tracker_state.get("events"):
        return chat_history

    for event in tracker_state.get("events"):
        text = event.get("text")
        if event.get("event") == "user":
            role = "user_id=" + user_id if user_id else "user"
            chat_history.append(f"{role}:{text.strip()}")
        elif event.get("event") == "bot":
            chat_history.append(f"bot:{text.strip()}")
    return "\n".join(chat_history[-5:])


class LabelEntityItem(BaseModel):
    label: str = Field(description="标签，比如：SKU")  # 大模型根据用户输入和标签，解析后填充到label
    entity: str = Field(description="实体文本")  # 大模型从用户的输入里提取的实体


# 节点路径输出列表
class LabelEntityOutput(BaseModel):
    outputs: list[LabelEntityItem]  # 标签-实体对


class GraphRAG(InformationRetrieval):
    def __init__(self, embeddings):
        InformationRetrieval.__init__(self, embeddings)

        self.optional_label = (
            "- Category1:   一级分类，如“食品饮料”、“家用电器”、“手机”"
            "- Category2:   二级分类，如“大家电”、“香水彩妆”"
            "- Category3:   三级分类，如“手机”、“香水”、“笔记本”"
            "- Trademark:   品牌，如“华为”、“索芙特”、“金沙河”"
            "- SPU:         商品名称，如“华为Mate 40 pro”"
            "- SKU:         单品名称，如“联想（Lenovo） 拯救者Y9000P 2022 16英寸游戏笔记本电脑 i9-12900H RTX3070Ti 钛晶灰”"
            "- Attr:        商品属性值，如“70英寸”、“蓝色”、“非有机食品”"
            "- User:        用户ID，如“176”"
        )

        self.label_entity_prompt = ChatPromptTemplate.from_messages(
            [
                SystemMessagePromptTemplate.from_template(
                    "你是一个智能检索路由Agent。根据用户输入的语义判断是否抽取标签，规则如下："
                    "仅当问题涉及**用户自身行为**（如“我看过的”、“我收藏的”、“我之前浏览的”）时，才抽取User标签并填充用户ID"
                    "纯商品查询**绝对不抽取User标签**，比如：（如“非有机大米有哪些”、“推荐16英寸笔记本”）等问题"
                    "现在根据用户输入判断最可能需要的一个或多个标签以及每个标签对应的实体，作为后续Neo4j查询的节点路径\n"
                    '以严格JSON格式输出结果，比如“[{{"label": "SPU", "entity": "iPhone 16 Pro"}}]”。'
                    "可选标签类型:\n{optional_label}"
                ),
                HumanMessagePromptTemplate.from_template("用户输入：{input}")
            ]
        )

        # max_workers建议：5-10，不超过向量库/Neo4j的最大连接数
        self.THREAD_POOL = ThreadPoolExecutor(max_workers=8)

        self.generate_cypher_prompt = ChatPromptTemplate.from_messages([
            SystemMessagePromptTemplate.from_template(
                """
                    你是一个Cypher查询生成器
                    现在根据用户输入和节点路径，参照schema生成准确的Cypher查询语句
                    **注意：查询结果中不能包含嵌入向量等多余属性，并且只需要限制返回前5条内容**
                    请严格遵守，仅返回Cypher语句
                    schema: {schema}
                """
            ),
            HumanMessagePromptTemplate.from_template(
                "节点路径：{node_path}"
                "用户输入 {input}"
                "Cypher语句："
            )
        ])

        self.validate_cypher_prompt = ChatPromptTemplate.from_messages([
            SystemMessagePromptTemplate.from_template(
                """
                    "你是一位Cypher专家，正在审查一位初级开发人员编写的Cypher语句。你需要根据schema和用户输入，检查如下内容：\n"
                    "* Cypher语句中是否有任何语法错误？\n"
                    "* Cypher语句中的关系方向是否符合schema中的定义？\n"
                    "* Cypher语句中是否漏定义了变量或使用了未定义的变量？\n"
                    "* Cypher语句检索出的内容能否用于回答用户的问题？\n"
                    '以严格列表格式输出错误信息，比如“["错误1", "错误2"]”，始终解释schema与Cypher语句之间的差异。'
                    "如果确认没有问题，返回空字符串 ok。\n"
                    schema:{schema}
                """
            ),
            HumanMessagePromptTemplate.from_template(
                "Cypher语句：{cypher_query}"
                "节点路径：{node_path}"
                "用户问题：{input}"
            )
        ])

        self.correct_cypher_prompt = ChatPromptTemplate.from_messages([
            SystemMessagePromptTemplate.from_template(
                """
                    你是一个Cypher专家
                    现在根据schema和Cypher查询语句，修正Cypher查询语句
                    请严格遵守，仅返回Cypher语句
                    schema: {schema}
                """
            ),
            HumanMessagePromptTemplate.from_template(
                "Cypher语句：{cypher_query}"
                "节点路径：{node_path}"
                "用户输入：{input}"
                "错误信息：{errors}"
                "修正后的Cypher语句："
            )
        ])

    def connect(
            self,
            config: EndpointConfig,
    ) -> None:
        neo4j_url = config.kwargs["neo4j_url"]
        neo4j_auth = tuple(config.kwargs["neo4j_auth"])

        # 创建neo4j的driver
        self.driver = GraphDatabase.driver(uri=neo4j_url, auth=neo4j_auth)

        # Neo4j Graph 包装器获取schema
        graph = Neo4jGraph(neo4j_url, neo4j_auth[0], neo4j_auth[1], enhanced_schema=True)
        self.neo4j_schema = graph.schema

        """
        'relationships': [
            {'end': 'SKU', 'start': 'User', 'type': 'View'},
            {'end': 'SPU', 'start': 'SKU', 'type': 'Belong'},
            {'end': 'Attr', 'start': 'SKU', 'type': 'Have'},
            {'end': 'Trademark', 'start': 'SPU', 'type': 'Belong'}, 
            {'end': 'Category3', 'start': 'SPU', 'type': 'Belong'}, 
            {'end': 'Category2', 'start': 'Category3', 'type': 'Belong'}, 
            {'end': 'Category1', 'start': 'Category2', 'type': 'Belong'}]}
        """
        # Neo4j 关系列表
        relationship_schema = [
            Schema(el['start'], el['type'], el['end'])
            for el in graph.structured_schema.get("relationships")
        ]

        # Cypher 查询语句修正器
        self.cypher_query_corrector = CypherQueryCorrector(relationship_schema)

        # 调用代码生成模型
        model_name = "qwen3-coder-480b-a35b-instruct"
        dotenv.load_dotenv("../.env")
        model_api_key = os.getenv("TONGYI_API_KEY")
        self.llm = ChatTongyi(model=model_name, api_key=model_api_key)

        model_name = "gpt-5.2-chat-latest"
        model_base_url = os.getenv("CLOSEAI_BASE_URL")
        model_api_key = os.getenv("CLOSEAI_KEY_API")
        self.llm_gpt = ChatOpenAI(
            model=model_name,
            base_url=model_base_url,
            api_key=model_api_key,
            temperature=1
        )

    async def search(
            self,
            query: Text,
            tracker_state: dict[str, Any],
            threshold: float = 0.0,
    ) -> SearchResultList:
        query = (query or "").strip()

        # 用户查询为空直接返回
        if not query:
            return SearchResultList.from_document_list([Document('')])

        # 获取用户id
        user_id = tracker_state.get("slots", {}).get("user_id")

        # 获取聊天历史
        chat_history = get_chat_history(tracker_state, user_id)

        # 获取标签和实体抽取
        entry_node = self.get_label_entity(chat_history)

        # 根据节点路径进行混合检索
        retrieval_nodes = await self.mix_retrieval(entry_node, 10)

        # 生成Cypher语句
        cypher_query = self.generate_cypher(query, retrieval_nodes)

        # 验证Cypher语句
        errors = self.validate_cypher(query, retrieval_nodes, cypher_query)

        # 矫正Cypher
        if errors != "ok":
            # Cypher语法和业务逻辑矫正
            cypher_query = self.correct_cypher(query, entry_node, cypher_query, errors)

            #  节点关系矫正
            cypher_query = self.cypher_query_corrector(cypher_query)

            logger.info("Cypher矫正:%s", cypher_query)

        res = SearchResultList.from_document_list([Document('')])
        try:
            # 执行Cypher
            records = self.driver.execute_query(cypher_query).records

            # 将结果转为Document返回
            docs = [Document(str(dict(record))) for record in records]
            res = SearchResultList.from_document_list(docs)
        except Exception as e:
            logger.warning("执行Cypher异常:%s", e)
        logger.info("检索结果:%s", res)
        return res

    def get_label_entity(self, chat_history):
        """
        获取标签和实体抽取
        :param chat_history:
        :return:
        """

        # 创建prompt
        prompt = self.label_entity_prompt.format_prompt(
            optional_label=self.optional_label,
            input=chat_history
        )

        llm_output = self.llm_gpt.with_structured_output(schema=LabelEntityOutput).invoke(prompt)
        outputs = llm_output.outputs

        logger.info("标签-实体：%s", outputs)

        return outputs

    async def mix_retrieval(self, label_entity_list: List[LabelEntityOutput], top_k=10):
        """
        根据节点路径混合检索（向量检索、关键字检索）
        :param node_path:
        :param top_k:
        :return:
        """
        pairs = []
        retrieval_nodes = {}

        for label_entity in label_entity_list:

            # 跳过空实体
            if not label_entity.entity:
                continue

            # 如果是用户标签就查询用户节点，并添加到检索节点组
            if label_entity.label == "User":
                user_node = self.driver.execute_query(
                    "MATCH (n:User) WHERE n.user_id = $user_id RETURN n",
                    {"user_id": int(label_entity.entity)}
                )

                retrieval_nodes.setdefault(label_entity.label, []).append(user_node)

            # 如果不是用户标签，就直接添加到(标签-实体)对
            else:
                pairs.append((label_entity.label, label_entity.entity))

        # 如果(标签-实体)对为空，就不用向量、关键词检索，直接返回检索节点组作进行检索
        if not pairs:
            return retrieval_nodes

        # 分离标签列表和实体列表
        labels, entities = zip(*pairs)
        labels, entities = list(labels), list(entities)

        # 对每个实体文本进行语义分词和正则校验后合并，得到 [xxx, xxx OR xxx OR xxx, xxx, xxx...] 用于关键词检索
        query_texts = [
            # 将列表里多个元素用OR进行拼接，如果列表里只有一个元素，则直接返回该元素，不进行拼接
            " OR ".join(
                [
                    word.strip()
                    for word in jieba.lcut(entity)
                    if re.fullmatch(r"[a-zA-Z0-9\u4e00-\u9fa5]+", word.strip())
                ]
            ) for entity in entities
        ]

        # 对每个实体文本进行嵌入，得到嵌入向量
        query_vectors = self.embeddings.embed_documents(entities)

        tasks = []

        # 使用每个实体的向量和关键词进行混合查询
        for label, query_text, query_vector in zip(labels, query_texts, query_vectors):
            # 为每个标签创建检索器
            retriever = HybridRetriever(
                self.driver,
                vector_index_name=f"{label.lower()}_vector",  # 关键词匹配属性
                fulltext_index_name=f"{label.lower()}_fulltext",  # 向量匹配属性
            )

            tasks.append(
                # 把每个新建的线程任务包装成协程任务返回
                # 把线程任务包装成协程任务的目的是为了通过异步协程不占用主线程执行，如果直接调用线程池的future.result()，每一步都会阻塞主线程
                asyncio.wrap_future(
                    self.THREAD_POOL.submit(
                        retriever.get_search_results,  # 根据关键词匹配和项链匹配进行混合检索
                        query_text,
                        query_vector,
                        top_k,  # 目标数量默认是10个
                        effective_search_ratio=2  # 让检索方法查2倍于目标数量的候选结果，实现不漏优质结果、提升结果质量的目的
                    )
                )
            )

        # 把多个协程任务添加到事件循环里异步并发执行，等待所有任务并行执行完毕并返回结果后接着执行下一步
        # asyncio 事件循环会主动交出控制权，去执行其他‘异步任务’
        results = await asyncio.gather(*tasks)

        # 解析结果，每个节点格式：{'Attr': [{'attr_value': '白色', 'score': 1.0}, {'attr_value': '蓝色', 'score': 0.8606282700494534}, {'attr_value': '红色', 'score': 0.8346970287831258}, {'attr_value': '黑色', 'score': 0.8325338020603342}, {'attr_value': '浮光白', 'score': 0.7805633135099279}, {'attr_value': '冰雾白', 'score': 0.7743305060607625}, {'attr_value': '冰魄白', 'score': 0.7612142265908904}, {'attr_value': '明月灰', 'score': 0.7483655726517293}, {'attr_value': '防晒', 'score': 0.7462936253510195}, {'attr_value': '口红', 'score': 0.7400875804549252}], 'User': [EagerResult(records=[], summary=<neo4j._work.summary.ResultSummary object at 0x000001BA976C9110>, keys=['n'])]}
        for label_, result in zip(labels, results):
            retrieval_nodes.setdefault(label_, []).extend(
                [
                    {
                        # <Record node={'embedding': None, 'attr_value': '黑色', 'attr_name': '颜色', 'fulltext': '黑色'} nodeLabels=['Attr'] elementId='4:d5039ac0-e8a0-4b25-9b00-3a45594c186e:145' id='4:d5039ac0-e8a0-4b25-9b00-3a45594c186e:145' score=0.8325338020603342>
                        f"{label_.lower()}_name": record["node"][f"{label_.lower()}_name"],
                        "score": record["score"]
                    }
                    for record in result.records
                ]
                if label_ != 'Attr'
                else [
                    {
                        f"{label_.lower()}_value": record["node"][f"{label_.lower()}_value"],
                        "score": record["score"]
                    }
                    for record in result.records
                ]
            )

        logger.info("节点路径:%s", retrieval_nodes)

        return retrieval_nodes

    def generate_cypher(self, query, retrieval_nodes):
        """
        生成Cypher语句
        :param query:
        :param retrieval_nodes:
        :return:
        """
        prompt = self.generate_cypher_prompt.format_prompt(schema=self.neo4j_schema, input=query,
                                                           node_path=retrieval_nodes)

        # 生成Cypher语句
        llm_output = self.llm.invoke(prompt)

        # 提取Cypher语句
        cypher = extract_cypher(llm_output.content)

        logger.info("Cypher：%s", cypher)

        return cypher

    def validate_cypher(self, query, retrieval_nodes, cypher_query):
        """
        验证Cypher语句
        :param query:
        :param retrieval_nodes:
        :param cypher_query:
        :return:
        """
        errors = ""

        try:
            # 执行 EXPLAIN 命令，让 Neo4j 只返回查询的执行计划
            # 用 EXPLAIN 验证 Cypher 查询的语法是否合法，同时捕获语法错误
            self.driver.execute_query(f"explain {cypher_query}")
        except CypherSyntaxError as e:
            errors += f"{e}\n"

        # Cypher验证提示词
        prompt = self.validate_cypher_prompt.format_prompt(
            schema=self.neo4j_schema,
            input=query,
            cypher_query=cypher_query,
            node_path=retrieval_nodes
        )

        # 进一步验证Cypher
        llm_output = self.llm.invoke(prompt)

        errors += llm_output.content

        logger.info("Cypher验证结果：%s", llm_output.content)

        return errors

    def correct_cypher(self, query, retrieval_nodes, cypher_query, errors):
        """
        Cypher矫正
        :param query:
        :param entry_node:
        :param cypher_query:
        :return:
        """

        prompt = self.correct_cypher_prompt.format_prompt(
            schema=self.neo4j_schema,
            input=query,
            cypher_query=cypher_query,
            node_path=retrieval_nodes,
            errors=errors
        )

        # Cypher矫正
        llm_output = self.llm.invoke(prompt)

        # 提取Cypher语句
        cypher = extract_cypher(llm_output.content)

        logger.info("校正后的Cypher：%s", cypher)

        return cypher


if __name__ == '__main__':
    neo4j_url = "neo4j://localhost:7687"
    neo4j_auth = ("neo4j", "12345678")


    class BgeEmbedding(Embeddings):
        def __init__(self):
            self.model = SentenceTransformer("../models/bge-base-zh-v1.5")

        def embed_query(self, text: str) -> List[float]:
            return self.embed_documents([text])[0]

        def embed_documents(self, texts: List[str]) -> List[List[float]]:
            embeddings = self.model.encode(texts, batch_size=64,
                                           normalize_embeddings=True)  # text=['白色', '256GB', '手机']

            # map()把embeddings向量的每个numpy.float32/64数值都转成Python原生的float类型，返回map迭代器
            # list调用map迭代器逐个取出迭代器中转换好的浮点型向量，并打包为python原生list添加到embed_documents列表
            embed_documents = []
            for embedding in embeddings:
                embedding = map(float, embedding)
                embed_documents.append(list(embedding))

            return embed_documents

            # return [list(map(float, embedding)) for embedding in embeddings]


    async def test_retrieval(query):
        config = EndpointConfig(
            neo4j_url=neo4j_url,
            neo4j_auth=neo4j_auth
        )

        graph_rag = GraphRAG(BgeEmbedding())
        graph_rag.connect(config)

        await graph_rag.search(query, {
            "slots": {"user_id": "25"},
            "events": [{"event": "user", "text": query}]
        })


    # query = "非有机的大米有哪些，都是什么品牌的？"
    # query = "我之前看到过一款平板电视还不错，我记得是70多的，能帮我找下是哪个吗" 25
    # query = "有没有带保湿功能的润唇膏，都是什么品牌的，帮我详细介绍下"
    # query = "准备换部小米手机，有没有几款口碑好的推荐呀？"
    # query = "我有购买苹果手机的需求，麻烦推荐几款合适的机型"
    # query = "想入手一台 4K 分辨率的智能电视，有没有合适的推荐？"

    # asyncio.run(test_retrieval(query))
