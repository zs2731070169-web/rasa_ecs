import uuid
from datetime import datetime, timedelta
from typing import Any, Text, Dict, List

from rasa_sdk import Action, Tracker
from rasa_sdk.events import SlotSet, ActionExecutionRejected
from rasa_sdk.executor import CollectingDispatcher
from sqlalchemy import or_, and_

from entities import OrderDetail, Postsale, PostsaleReason
from utils.db_utils import SessionFactory


class AskOrderDetailIds(Action):
    """查询订单下可以售后的商品列表进行选择"""

    def name(self) -> Text:
        return "action_ask_order_detail_ids"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:

        order_id = tracker.get_slot("order_id")

        with SessionFactory() as session:
            order_details = (
                session.query(OrderDetail)
                .filter(
                    OrderDetail.order_id == order_id,  # 查询指定订单下的所有商品
                    or_(
                        ~OrderDetail.postsale.any(),  # 该订单详情没有任何一条售后信息
                        and_(
                            OrderDetail.postsale.any(),
                            OrderDetail.postsale.any(Postsale.complete_time != None)  # 订单存在售后记录且所有售后已经完成
                        )
                    )
                )
                .all()
            )

            # 如果存在订单详情就返回商品选项列表
            if order_details:
                buttons = [
                    {
                        "title": f"{order_detail.order_detail_id} -\
                            {order_detail.sku_name} × {order_detail.sku_count} -\
                            {order_detail.total_amount}-{order_detail.discount_amount}={order_detail.final_amount}",
                        "payload": f"/SetSlots(order_detail_ids={order_detail.order_detail_id})"
                    } for order_detail in order_details
                ]

                # 如果订单下有多个商品就展示“选择全部”按钮
                if len(buttons) > 1:
                    buttons.append(
                        {
                            "title": "选择全部",
                            "payload": f"/SetSlots(order_detail_ids={'&'.join([order_detail.order_detail_id for order_detail in order_details])})"
                        }
                    )

                buttons.append(
                    {
                        "title": "取消",
                        "payload": "/SetSlots(order_detail_ids=false)"
                    }
                )

                dispatcher.utter_message(text="该订单下可以售后的商品有：", buttons=buttons)

            else:
                dispatcher.utter_message(text="该订单下没有可以售后的商品")
                return [
                    SlotSet("order_detail_ids", 'false'),
                    ActionExecutionRejected("action_listen")  # 打断对用户监听
                ]

        return []


class AskPostsaleType(Action):
    """获取商品详情和售后类型"""

    def name(self) -> Text:
        return "action_ask_postsale_type"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:
        # 取出所有商品id的其中一条，如果有多条，会通过工作流循环逐条处理
        order_detail_ids = tracker.get_slot("order_detail_ids")
        order_detail_id = order_detail_ids.split("&")[0]

        # 获取商品信息
        with SessionFactory() as session:
            order_detail = (
                session.query(OrderDetail)
                .filter(OrderDetail.order_detail_id == order_detail_id)
                .first()
            )

        dispatcher.utter_message(
            text=f"- {order_detail.order_detail_id}\
                 - {order_detail.sku_name} × {order_detail.sku_count}\
                 - {order_detail.total_amount}-{order_detail.discount_amount}={order_detail.final_amount}\
                   请选择售后类型",
            buttons=[
                {
                    "title": "退货",
                    "payload": f"/SetSlots(postsale_type=退货)"
                },
                {
                    "title": "退款",
                    "payload": f"/SetSlots(postsale_type=退款)"
                },
                {
                    "title": "换货",
                    "payload": f"/SetSlots(postsale_type=换货)"
                },
                {
                    "title": "取消",
                    "payload": "/SetSlots(postsale_type=false)"
                }
            ])

        return []


class AskPostsaleReason(Action):
    """获取售后原因选项"""

    def name(self) -> Text:
        return "action_ask_postsale_reason"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:
        # 取出一条商品id
        order_detail_ids = tracker.get_slot("order_detail_ids")
        order_detail_id = order_detail_ids.split("&")[0]

        with SessionFactory() as session:
            # 获取该商品
            order_detail = (
                session.query(OrderDetail)
                .filter(OrderDetail.order_detail_id == order_detail_id)
                .first()
            )

            product_category = order_detail.sku.product_category

            # 根据品类获取该商品对应的售后原因
            reasons = (
                session.query(PostsaleReason)
                .filter(
                    or_(
                        PostsaleReason.product_category.is_(None),
                        PostsaleReason.product_category == product_category.product_category,
                    ),
                )
                .all()
            )

        # 构造按钮
        buttons = [
            {
                "title": reason.postsale_reason,
                "payload": f"/SetSlots(postsale_reason={reason.postsale_reason})"
            } for reason in reasons
        ]

        buttons.extend([
            {
                "title": "其他",
                "payload": f"/SetSlots(postsale_reason=other)"
            },
            {
                "title": "取消",
                "payload": "/SetSlots(postsale_reason=false)"
            }
        ])

        dispatcher.utter_message(
            text=f"- {order_detail.order_detail_id}\
             - {order_detail.sku_name} × {order_detail.sku_count}\
             - {order_detail.total_amount}-{order_detail.discount_amount}={order_detail.final_amount}\
               请选择售后类型",
            buttons=buttons
        )

        return []


class CommitPostsale(Action):
    """提交售后记录"""

    def name(self) -> Text:
        return "action_commit_postsale"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:
        # 取出一条商品id
        order_detail_ids = tracker.get_slot("order_detail_ids")
        order_detail_id = order_detail_ids.split("&")[0]

        # 获取售后类型和原因
        postsale_type = tracker.get_slot("postsale_type")
        postsale_reason = tracker.get_slot("postsale_reason")

        # 构造售后记录
        postsale = Postsale(
            postsale_id=uuid.uuid4().hex,
            create_time=datetime.now(),
            order_detail_id=order_detail_id,
            postsale_reason=postsale_reason,
            postsale_status="审核中",
            receive_id='',
            complete_time=None,
            refund_amount=None,
            postsale_type=postsale_type
        )

        with (SessionFactory() as session):
            # 查询商品信息
            order_detail = (
                session.query(OrderDetail)
                .filter(OrderDetail.order_detail_id == order_detail_id)
                .first()
            )

            # 添加收货人
            postsale.receive_id = order_detail.order.receive_id

            # 添加售后金额
            postsale.refund_amount = order_detail.final_amount if postsale_type != "换货" else None

            # 修改状态：如果原因是“不喜欢/不想要了”，且签收时间在7天内，且金额<100，且售后类型为退换或退款，无需审核
            if (postsale_reason == "不喜欢/不想要了"
                    and datetime.now() - order_detail.order.delivered_time < timedelta(days=7)
                    and order_detail.final_amount < 100
                    and postsale_type in ["退货", "退款"]):
                postsale.postsale_status = "退货" if postsale_type == "退货" else "退款"
                postsale.complete_time = datetime.now()
                dispatcher.utter_message(text=f"您的{postsale_type}申请已提交，{postsale_type}成功，钱款立刻返回给用户")

            # 修改原因：如果是其他原因，从用户获取售后信息
            elif postsale_reason == "其他":
                postsale.postsale_reason = tracker.latest_message['text']
                dispatcher.utter_message(text=f"您的{postsale_type}申请已提交，审核结果将在48小时内通知您")

            else:
                dispatcher.utter_message(text=f"您的{postsale_type}申请已提交，审核结果将在48小时内通知您")

            # 添加售后记录
            session.add(postsale)
            session.commit()

        # 从商品id序列中去掉已售后的商品
        return [SlotSet("order_detail_ids", '&'.join(order_detail_ids.split('&')[1:]))]
