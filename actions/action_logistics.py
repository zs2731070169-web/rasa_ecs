from datetime import datetime
from typing import Any, Text, Dict, List

from rasa_sdk import Action, Tracker
from rasa_sdk.events import SlotSet
from rasa_sdk.executor import CollectingDispatcher
from sqlalchemy.orm import joinedload

from entities import LogisticsCompany, OrderInfo, Logistics, LogisticsComplaint, LogisticsComplaintsRecord
from utils.db_utils import SessionFactory


class QueryLogisticsCompany(Action):
    """查询数据库获取快递公司列表"""

    def name(self) -> Text:
        return "action_query_logistics_company"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:
        with SessionFactory() as session:
            company_list = session.query(LogisticsCompany).all()

        message = []
        message.extend(["快递公司列表:"] + [f"- {company.company_name}" for company in company_list])

        dispatcher.utter_message(text="\n".join(message))

        return []


class QueryLogisticsInfo(Action):
    """根据订单获取物流信息"""

    def name(self) -> Text:
        return "action_query_logistics_info"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:
        order_id = tracker.get_slot("order_id")

        # 查询订单信息
        with SessionFactory() as session:
            order_info = (
                session.query(OrderInfo)
                .options(joinedload(OrderInfo.logistics))
                .options(joinedload(OrderInfo.order_detail))
                .filter_by(order_id=order_id)
                .first()
            )

        logistics = order_info.logistics[0]

        # 封装返回结果
        message = [f"- **订单ID**：{order_id}"]
        message.extend(
            [
                f"  - {detail.sku_name} × {detail.sku_count}" for detail in order_info.order_detail
            ]
        )
        message.append(f"- **物流ID**：{logistics.logistics_id}")
        message.append("- **物流信息**")

        if logistics.logistics_tracking:
            message.append("  - " + "\n  - ".join(logistics.logistics_tracking.split("\n")))
        else:
            message.append("  - 暂无详细物流跟踪信息")

        # 返回给用户
        dispatcher.utter_message(text="\n".join(message))

        # 设置物流id
        return [SlotSet(key="logistics_id", value=logistics.logistics_id)]


class AskLogisticsComplaint(Action):
    """获取物流投诉并返回到界面"""

    def name(self) -> Text:
        return "action_ask_logistics_complaint"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:
        # 获取物流单号
        logistics_id = tracker.get_slot("logistics_id")

        # 额外：先判断logistics_id是否有效（提前规避无效查询）
        if not logistics_id or logistics_id == "null":
            dispatcher.utter_message(text="当前物流单号无效，请先查询有效的订单物流信息~")
            return []

        # 获取物流信息
        with SessionFactory() as session:
            logistics = (
                session.query(Logistics)
                .filter_by(logistics_id=logistics_id)
                .first()
            )

        # 获取物流状态
        logistics_status = "已发货" if logistics.delivered_time is None else "已签收"

        # 获取该状态对应的投诉选项条目
        with SessionFactory() as session:
            logistics_complaints = (
                session.query(LogisticsComplaint)
                .filter_by(logistics_status=logistics_status)
                .all()
            )

        # 封装按钮
        buttons = [
                      {
                          "title": complaint.logistics_complaint,
                          "payload": f"/SetSlots(logistics_complaint={complaint.logistics_complaint})"
                      }
                      for complaint in logistics_complaints
                  ] + [
                      {
                          "title": "其他",
                          "payload": f"/SetSlots(logistics_complaint=other)"
                      },
                      {
                          "title": "取消投诉",
                          "payload": f"/SetSlots(logistics_complaint=false)",
                      },
                  ]

        dispatcher.utter_message(text="请选择要反馈的问题", buttons=buttons)

        return []


class RecordLogisticsComplaint(Action):
    """保存投诉信息"""

    def name(self) -> Text:
        return "action_record_logistics_complaint"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:

        # 获取物流单号
        logistics_id = tracker.get_slot("logistics_id")

        # 获取用户id
        user_id = tracker.get_slot("user_id")

        # 获取投诉类型
        logistics_complaint = tracker.get_slot("logistics_complaint")

        # 处理其他投诉获取投诉内容
        if logistics_complaint == "other":
            logistics_complaint = tracker.latest_message["text"]
            dispatcher.utter_message(text=f"已收到您反馈的 {logistics_id} 的 {logistics_complaint} 问题，我们会尽快处理")
            return [SlotSet("logistics_complaint", logistics_complaint)]
        # 处理标准投诉内容
        else:
            with SessionFactory() as session:
                session.add(
                    LogisticsComplaintsRecord(
                        logistics_id=logistics_id,
                        logistics_complaint=logistics_complaint,
                        user_id=user_id,
                        complaint_time=datetime.now(),
                    )
                )
                session.commit()

            dispatcher.utter_message(text=f"已收到您反馈的 {logistics_id} 的 {logistics_complaint} 问题，我们会尽快处理")

        return []
