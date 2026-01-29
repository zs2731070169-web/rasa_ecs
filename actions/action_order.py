from datetime import datetime, timedelta
from typing import Any, Text, Dict, List
from uuid import uuid4

from rasa_sdk.events import SlotSet, ActionExecutionRejected
from rasa_sdk import Action, Tracker
from rasa_sdk.executor import CollectingDispatcher
from sqlalchemy import and_, or_, func
from sqlalchemy.orm import joinedload

from entities import OrderInfo, Postsale, ReceiveInfo, Region
from utils.db_utils import SessionFactory


class AskOrderId(Action):
    """根据业务类型查询订单id"""

    def name(self) -> Text:
        return "action_ask_order_id"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[dict[str, Any]] | None:

        # 查询订单信息（概要-状态-详情）
        with SessionFactory() as session:
            order_infos = (
                session.query(OrderInfo)
                .options(joinedload(OrderInfo.order_detail))
                .filter(self.query_conditions(tracker))  # 根据query_order_type判断查询类型
                .all()
            )

        # 获取订单数量
        order_infos_num = len(order_infos)

        # 如果订单数量=1，直接返回用户是/否
        if order_infos_num == 1:
            order_info = order_infos[0]
            dispatcher.utter_message(
                text=f"你你有一笔订单，订单号为：{order_info.order_id}. 是否查询？",
                buttons=[
                    {"title": "是", "payload": f"/SetSlots(order_id={order_info.order_id})"},
                    {"title": "否", "payload": "/SetSlots(order_id=false)"},
                ]
            )
        # 如果订单数量>1，返回所有订单，让用户选择
        elif order_infos_num > 1:
            dispatcher.utter_message(
                text=f"你你有多笔订单，请选择：",
                buttons=[
                            {
                                "title": "\n".join(
                                    [f"[{order_info.order_status}] 订单ID: {order_info.order_id}"] +
                                    [f"{order_detail.sku_name} × {order_detail.sku_count}" for order_detail in
                                     order_info.order_detail]
                                ),
                                "payload": f"/SetSlots(order_id={order_info.order_id})"
                            }
                            for order_info in order_infos
                        ] + [
                            {
                                "title": "返回",
                                "payload": "/SetSlots(order_id=false)"
                            }
                        ]
            )
        else:
            # 订单数量=0，返回用户没有订单
            dispatcher.utter_message(text="你没有订单")
            # 订单id置为空，打断动作监听
            return [SlotSet("order_id", "false"), ActionExecutionRejected("action_listen")]

    # 根据条件返回查询类型
    def query_conditions(self, tracker):
        user_id = tracker.get_slot("user_id")
        query_order_type = tracker.get_slot("query_order_type")

        match query_order_type:
            # 根据订单id查询物流详情
            case "shipped":
                return and_(
                    OrderInfo.user_id == user_id,
                    OrderInfo.order_status == "已发货"
                )
            case "shipped_delivered":
                return and_(
                    OrderInfo.user_id == user_id,
                    OrderInfo.order_status.in_(["已签收", "已发货"])
                )
            case "completed":
                # 查询进行中，或3日内已完成的订单
                return and_(
                    OrderInfo.user_id == user_id,
                    or_(
                        and_(
                            OrderInfo.order_status != "已完成",
                            OrderInfo.order_status != "已取消"
                        ),
                        and_(
                            OrderInfo.order_status == "已完成",
                            OrderInfo.complete_time > datetime.now() - timedelta(days=3)
                        )
                    )
                )
            case "pending_ship_payment":
                return and_(
                    OrderInfo.user_id == user_id,
                    OrderInfo.order_status.in_(["待付款", "待发货"]),
                )
            case "received_sales_service_complete":
                return and_(
                    OrderInfo.user_id == user_id,
                    OrderInfo.order_status.in_(["已签收", "已完成"])
                )
            case _:
                return None


class QueryOrderDetail(Action):

    def name(self) -> Text:
        return "action_query_order_detail"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:

        # 获取订单id
        order_id = tracker.get_slot("order_id")

        # 查询订单信息
        with SessionFactory() as session:
            order_info = (
                session.query(OrderInfo)
                .options(joinedload(OrderInfo.order_detail))
                .options(joinedload(OrderInfo.receive))
                .options(joinedload(OrderInfo.logistics))
                .filter(OrderInfo.order_id == order_id)
                .first()
            )

        # 拼接订单详情

        order_detail_message = [f"- [{order_info.order_status}] **订单ID**:{order_id}"]

        for k, v in {
            "  - 创建时间:": order_info.create_time if order_info.create_time else "",
            "  - 支付时间:": order_info.payment_time if order_info.payment_time else "",
            "  - 签收时间:": order_info.delivered_time if order_info.delivered_time else "",
            "  - 完成时间:": order_info.complete_time if order_info.complete_time else "",
        }.items():
            order_detail_message.append(f"{k}: {v}")

        total_amount = 0.0
        discount_amount = 0.0
        final_amount = 0.0

        order_detail_message.append("- **订单明细**:")
        for order_detail in order_info.order_detail:
            order_detail_message.append(
                f"  - {order_detail.sku_name} × {order_detail.sku_count} | \
                {order_detail.total_amount} - {order_detail.discount_amount} = {order_detail.final_amount}"
            )
            total_amount += float(order_detail.total_amount)
            discount_amount += float(order_detail.discount_amount)
            final_amount += float(order_detail.final_amount)

        order_detail_message.append(f"- **合计**: {total_amount} - {discount_amount} = {final_amount}")

        order_detail_message.extend(
            [
                "- **收货信息**:",
                f"  - 收货人: {order_info.receive.receiver_name}",
                f"  - 联系电话: {order_info.receive.receiver_phone}",
                f"  - 收货地址: {order_info.receive.receive_province}\
                {order_info.receive.receive_city}\
                {order_info.receive.receive_district}\
                {order_info.receive.receive_street_address}"
            ]
        )

        logistics = order_info.logistics

        if logistics:
            order_detail_message.append("- **最近物流信息**:")
            # 一笔订单对应一个物流
            order_detail_message.append(f"  - {logistics[0].logistics_tracking.splitlines()[-1]}")

        dispatcher.utter_message(text="\n".join(order_detail_message))

        # 拼接售后详情

        if order_info.order_status < "售后中":
            return []

        order_detail_ids = [order_detail.order_detail_id for order_detail in order_info.order_detail]

        # 查询每个订单明细最新的售后信息
        with SessionFactory() as session:
            sub_query = (
                session.query(Postsale.order_detail_id, func.max(Postsale.create_time).label("max_time"))
                .filter(Postsale.order_detail_id.in_(order_detail_ids))
                .group_by(Postsale.order_detail_id)
                .subquery()
            )
            postsales = (
                session.query(Postsale)
                .join(
                    sub_query,
                    and_(
                        Postsale.order_detail_id == sub_query.c.order_detail_id,
                        Postsale.create_time == sub_query.c.max_time
                    )
                )
                .options(joinedload(Postsale.logistics))
                .options(joinedload(Postsale.order_detail))
                .all()
            )

        if not postsales:
            return []

        for postsale in postsales:
            postsale_message = [
                f"- [{postsale.postsale_status}]**售后ID**: {postsale.postsale_id}",
                "- **订单明细**:",
                f"  - {postsale.order_detail.sku_name} × {postsale.order_detail.sku_count}",
                f"- 退款金额: {postsale.refund_amount}"
            ]

            if logistics:
                postsale_message.append("- **最近物流信息**:")
                order_logistics = sorted(logistics, key=lambda x: x.create_time, reverse=True)
                # 一个售后对应多个物流
                postsale_message.append(f"  - {order_logistics[0].logistics_tracking.splitlines()[-1]}")

            dispatcher.utter_message(text="\n".join(postsale_message))

        return []


class AskReceiveId(Action):
    """获取收货地址，并进行收获地址修改操作"""

    def name(self) -> Text:
        return "action_ask_receive_id"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:
        order_id = tracker.get_slot("order_id")

        with SessionFactory() as session:
            # 获取所有收货地址
            receive_infos = (
                session.query(ReceiveInfo)
                .filter(ReceiveInfo.user_id == tracker.get_slot("user_id"))
                .all()
            )

            # 获取当前订单
            receiver = (
                session.query(OrderInfo)
                .filter(OrderInfo.order_id == order_id)
                .first().receive
            )

        # 返回给用户选择buttons，并收集receive_id
        dispatcher.utter_message(
            text="请选择现有的收货信息，或修改并新建收货信息",
            buttons=[
                        {
                            "title": f"收货人姓名：{receive_info.receiver_name} - \
                                联系电话：{receive_info.receiver_phone} - \
                                收货地址：{receive_info.receive_province}\
                                {receive_info.receive_city}\
                                {receive_info.receive_district}\
                                {receive_info.receive_street_address}",
                            "payload": f"/SetSlots(receive_id={receive_info.receive_id})"
                        }
                        for receive_info in receive_infos
                    ] +
                    [
                        {
                            "title": "修改并新建收货信息",
                            "payload": f"/SetSlots(receive_id=modify)",
                        },
                        {
                            "title": "取消修改",
                            "payload": f"/SetSlots(receive_id=false)",
                        }
                    ]
        )

        # 初始化订单现有收货地址
        return [
            SlotSet("receiver_name", receiver.receiver_name),
            SlotSet("receiver_phone", receiver.receiver_phone),
            SlotSet("receive_province", receiver.receive_province),
            SlotSet("receive_city", receiver.receive_city),
            SlotSet("receive_district", receiver.receive_district),
            SlotSet("receive_street_address", receiver.receive_street_address)
        ]


class AskReceiveProvince(Action):
    """获取收货人地址- 省"""

    def name(self) -> Text:
        return "action_ask_receive_province"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:
        with SessionFactory() as session:
            provinces = session.query(Region.province).distinct().all() # 返回列表的每个元素是一个元组

        dispatcher.utter_message(
            text="请选择省份",
            buttons=[
                {
                    "title": province[0],
                    "payload": f"/SetSlots(receive_province={province[0]})"
                }
                for province in provinces
            ]
        )

        return []


class AskReceiveCity(Action):
    """获取收货人地址- 市"""

    def name(self) -> Text:
        return "action_ask_receive_city"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:
        with SessionFactory() as session:
            cities = (
                session.query(Region.city)
                .filter(Region.province == tracker.get_slot("receive_province"))
                .distinct().all()
            )

        dispatcher.utter_message(
            text="请选择城市",
            buttons=[
                {
                    "title": city[0],
                    "payload": f"/SetSlots(receive_city={city[0]})"
                }
                for city in cities
            ]
        )

        return []


class AskReceiveDistrict(Action):
    """获取收货人地址- 区"""

    def name(self) -> Text:
        return "action_ask_receive_district"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:
        with SessionFactory() as session:
            districts = (
                session.query(Region.district)
                .filter(Region.city == tracker.get_slot("receive_city"))
                .distinct()
                .all()
            )

        dispatcher.utter_message(
            text="请选择区",
            buttons=[
                {
                    "title": district[0],
                    "payload": f"/SetSlots(receive_district={district[0]})"
                }
                for district in districts
            ]
        )

        return []


class AskSetReceiveInfo(Action):

    def name(self) -> Text:
        return "action_ask_set_receive_info"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:

        # 接收人修改信息操作: 修改并新增地址信息("modify", "modified")、选择的已有地址(新选择的接收人id)、取消修改
        receive_id = tracker.get_slot("receive_id")

        # 获取是否保存更新收件人的标志位(true、false)
        set_receive_info = tracker.get_slot("set_receive_info")

        # 如果是自定义修改地址，封装新的收件人信息
        if receive_id in ("modify", "modified"):
            receive_info = ReceiveInfo(
                receive_id="rec" + uuid4().hex[:16],
                user_id=tracker.get_slot("user_id"),
                receiver_name=tracker.get_slot("receiver_name"),
                receiver_phone=tracker.get_slot("receiver_phone"),
                receive_province=tracker.get_slot("receive_province"),
                receive_city=tracker.get_slot("receive_city"),
                receive_district=tracker.get_slot("receive_district"),
                receive_street_address=tracker.get_slot("receive_street_address")
            )

        # 如果是选择已有地址
        else:
            with (SessionFactory() as session):
                receive_info = (
                    session.query(ReceiveInfo)
                    .filter(ReceiveInfo.receive_id == receive_id)
                    .first()
                )

        # 已经确认修改
        if set_receive_info:
            with SessionFactory() as session:
                # 如果是自定义修改地址
                if receive_id in ("modify", "modified"):
                    record_exists = (
                        session.query(ReceiveInfo)
                        .filter(
                            ReceiveInfo.user_id == receive_info.user_id,
                            ReceiveInfo.receiver_name == receive_info.receiver_name,
                            ReceiveInfo.receiver_phone == receive_info.receiver_phone,
                            ReceiveInfo.receive_province == receive_info.receive_province,
                            ReceiveInfo.receive_city == receive_info.receive_city,
                            ReceiveInfo.receive_district == receive_info.receive_district,
                            ReceiveInfo.receive_street_address == receive_info.receive_street_address
                        )
                        .first()
                    )

                    # 如果存在就提示用户
                    if record_exists:
                        dispatcher.utter_message(text="此收货信息已存在，将不再重复添加")
                    # 不存在就添加
                    else:
                        session.add(receive_info)
                        session.flush()  # 欲提交，可用于后续回滚

                # 查询订单的收获地址
                receive = (
                    session.query(OrderInfo)
                    .filter(OrderInfo.order_id == tracker.get_slot("order_id"))
                    .first()
                )

                # 自定义修改或用户选择后更新订单的收货地址
                receive.receive_id = receive_info.receive_id

                session.commit()

                dispatcher.utter_message(text="收货信息已修改")
        # 第一次触发，未确认修改，询问用户是否要取人修改
        else:
            dispatcher.utter_message(text="\n".join(
                [
                    f"- 收货人姓名：{receive_info.receiver_name}",
                    f"- 联系电话：{receive_info.receiver_phone}",
                    f"- 收货省份：{receive_info.receive_province}",
                    f"- 收货城市：{receive_info.receive_city}",
                    f"- 收货城区：{receive_info.receive_district}",
                    f"- 收货地址：{receive_info.receive_street_address}",
                ]
            ))

            dispatcher.utter_message(
                text="请确认收货信息",
                buttons=[
                    {
                        "title": "确认",
                        "payload": f"/SetSlots(set_receive_info=true)"
                    },
                    {
                        "title": "取消",
                        "payload": f"/SetSlots(set_receive_info=false)"
                    }
                ]
            )

        return []
