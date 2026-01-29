from typing import List

import uvicorn
from fastapi import FastAPI, APIRouter
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer

# 加载模型
model = SentenceTransformer("../models/bge-base-zh-v1.5")

# 请求参数
class EmbeddingReq(BaseModel):
    model: str
    input: List[str] | str

app = FastAPI()


@app.post("/embeddings")
def embedding(req: EmbeddingReq):
    batch_size = 64
    embed_input = req.input if isinstance(req.input, list) else [req.input]
    embeddings = model.encode(embed_input, batch_size=batch_size, normalize_embeddings=True)
    # ndarray 数组 转 python原生数组，返回结果的时候才能进行JSON序列化
    embeddings = embeddings.tolist()
    return {
        "object": "list",
        "data": [
            {
                "object": "embedding",
                "embedding": embedding,
                "index": i
            } for i, embedding in enumerate(embeddings)
        ]
    }


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=10010)
