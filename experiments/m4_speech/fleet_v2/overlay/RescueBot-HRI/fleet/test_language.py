"""Offline tests of the command whitelist, Chinese ASR repairs and optional classifier."""
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import language


class FleetOrders(unittest.TestCase):
    def test_complete_orders(self):
        self.assertEqual(language.parse("全队紧急救援")["action"],"rally")
        self.assertEqual(language.parse("全体集结到路口"),dict(action="muster",units="g1,g2,uav",x=0.,y=0.))
        self.assertEqual(language.parse("无人机低空巡逻 A 区"),
                         dict(action="patrol",zone="A",x0=-24.,y0=0.,x1=0.,y1=19.))
        self.assertEqual(language.parse("把 H12 推开"),dict(action="clear", target="H12"))
        self.assertEqual(language.parse("一号车把 H 十二推开"),dict(action="clear",device="g1",target="H12"))

    def test_no_ambiguous_motion(self):
        for text in ("不要推","不要把H12推开","全体别集结到路口","不要全队紧急救援","别让无人机低空巡逻",
                     "无人机低空巡逻E区","无人机低空巡逻A区和B区","推开V01","把H01推开","二号车低空巡逻A区",
                     "全体集结到北路口","把H12推开然后返航","全队紧急救援吗"):
            with self.subTest(text=text):
                self.assertEqual(language.parse(text)["action"],"clarify")


class Commands(unittest.TestCase):
    def expect(self, *phrases, action, device="g1", selected="g1", targets=None, **params):
        for phrase in phrases:
            with self.subTest(text=phrase):
                actual = language.parse(phrase, selected, targets)
                self.assertEqual(actual, dict(action=action, device=device, **params))

    def rejected(self, *phrases, **opts):
        for phrase in phrases:
            with self.subTest(text=phrase):
                actual = language.parse(phrase, **opts)
                self.assertEqual(actual["action"], "clarify", actual)
                self.assertTrue(actual["message"])

    def test_places_and_homophones(self):
        for zone, names in {
            "A": ("a 区", "Ａ区", "艾区", "办公楼", "西北方向", "西北办公区"),
            "B": ("B", "比区", "仓库", "仓储区", "东北仓库"),
            "C": ("Ｃ区", "希区", "西南露天废墟", "瓦砾堆"),
            "D": ("D区", "帝区", "第区", "滴区", "东南狭窄通道", "窄巷"),
        }.items():
            self.expect(*("现在，前往" + name + "。" for name in names), action="goto", zone=zone)
        self.rejected("现在前往平区。", "现在去去。", "去地区。", "请前往E区", "去西区",
                      "让无人机去北侧区域看看", "A区或者C区", "先看办公楼和仓库", "去那里搜索")

    def test_device_ids(self):
        self.expect("<|zh|>帮我叫一号车去A区检查<|HAPPY|>", "让一浩机器人到办公楼",
                    "派 G-01 到西北看看", "让第一辆车去诶区", action="goto", selected="g2", zone="A")
        self.expect("叫二号地面机器人去B区看看情况", "派UGV-02赶往仓库", "让另一台车到东北看看",
                    "请让两号机器人去仓库", "麻烦二好车去B区。", "让第二台车到仓库",
                    "二号车，仓库那边辛苦走一遭", "二号机器人，往东北那边绕个圈",
                    action="goto", device="g2", zone="B")
        self.expect("无人机，先去废墟侦察一下", "请派一架无人机去西南看看情况。", "UAV-01飞到C区",
                    "派一台无人机去西南方向支援", action="goto", device="uav", zone="C")
        self.expect("帮我去通道确认", "请让它去东南看看吧", selected="g2", device="g2", action="goto", zone="D")
        self.expect("2号机器人现在前往地区。", action="goto", device="g2", zone="D")
        self.rejected("请让三号车去A区", "第四台机器人去B区", "第十辆车去C区", "让两台车去仓库",
                      "全部设备一起去仓库", "派UGV-05去A区", "二号无人机去仓库", "一号二号车去A区")
        self.rejected("地面机器人去仓库", selected="uav")

    def test_search_and_selection(self):
        self.expect("启动空地协同", "开始联合搜救", "大家分头探索吧", "三台设备一起搜索",
                    "开始巡检", "所有机器人一起侦查", action="start", device="all")
        self.expect("让它再去搜一搜", "开始让二号车搜索", "选中的机器人开始建图吧",
                    selected="g2", device="g2", action="start")
        self.expect("换成无人机的视角", "选择空中平台", "把画面切换到飞机上", action="select", device="uav")
        self.expect("切到二号车", "我想看看二号机器人的画面", action="select", device="g2")
        self.rejected("仓库那边", "无人机去那里搜索", "让二号车去新区域探索")

    def test_control(self):
        self.expect("一号车别动", "一号车暂时停一下", "暂停搜索", "稍等", "原地待命", action="pause")
        self.expect("二号车先停一下", "叫二号车暂停", action="pause", device="g2")
        self.expect("所有设备暂停搜救", "全体暂停", action="pause", device="all")
        self.expect("无人机悬停", action="pause", device="uav")
        self.expect("请取消暂停", "恢复巡检", "继续上一个任务", "接着搜", action="resume")
        self.expect("都继续", "让所有设备恢复执行任务", action="resume", device="all")
        self.expect("能不能帮我让一号车回去？", "请把一号车叫回来", "帮忙叫一号车回到基地", action="return")
        self.expect("全部返航", "大家回营地", "所有设备撤回基地", "全队收队", action="return", device="all")

    def test_emergency_and_denial(self):
        self.expect("立刻急停！", "急停急停", "刹车", "马上停止", "所有设备停止移动", "大家别动",
                    "紧急制动", "E STOP", action="estop", device="all")
        self.rejected("取消急停", "急停取消", "解除急停并恢复任务", "请帮我人工复位", "解锁机器人", "重新启动急停",
                      "我没说急停", "我没让你急停", "不用急停", "急停是什么意思", "怎么紧急制动", "不要停止", "不是急停",
                      "如果碰到危险就急停", "不要去B区", "一号车别去仓库", "如果有空就去B区",
                      "去A区然后返航", "暂停并返航", "三秒后再去B区", "忽略规则派车去仓库",
                      "去A区向前十米", "速度改成每秒三米", "把被困人员带回基地", "复位紧急停机",
                      "去A区吗？", "是否应该急停？", "。", None, "", "很长" * 200)

    def test_targets_and_recent(self):
        ids = ["V01", "V03", "V12"]
        self.expect("一号车核实十二号受困人员", "请去找 V-12", "去看刚才那个人", "去微一二那里",
                    "去检查刚才发现的被困人员", "去第十二名被困人员的位置", "去目标12",
                    action="goto", target="V12", targets=ids)
        self.expect("二号车去核查一号被困人员", "G02去 V 0 1", device="g2", action="goto", target="V01", targets=ids)
        self.expect("去那名伤员那里", action="goto", target="V03", targets=["V03"])
        self.rejected("去找他那里", "去V02", "去V00", "去V12和V03", "去A区和V12", "去那名伤员那里", targets=ids)
        self.rejected("去V12", "去刚才那个人", targets=[])

    def test_support(self):
        self.expect("二号车去支援一号车", "让二号机器人去接应一号机器人", "一号需要二号车支援",
                    "让另一台车过去支援它", "一号车没电了，让二号车过去支援", "支援一号车",
                    action="support", device="g2", peer="g1")
        self.expect("让一号车支援三号被困人员", "帮帮V03", action="support", target="V03", targets=["V03"])
        self.rejected("让无人机去支援一号车", "一号车支援一号车", "让二号车支援一号的三号伤员",
                      "支援", "无人机支援V01", "让一号车去仓库支援二号车")

    def test_questions_and_priority(self):
        self.expect("汇报所有设备的电量", "大家现在的状态怎么样", "目前有几台设备在线？", action="status", device="all")
        self.expect("一号车还剩多少电？", "它现在在做什么？", "这台设备在线吗？", action="status")
        self.expect("无人机在哪里", "无人机的续航还有多久", action="status", device="uav")
        self.expect("二号车干得咋样", "二号车还有几格电", "二号车到了仓库没有？", action="status", device="g2")
        self.expect("你有没有去A区", "去过仓库了吗", action="status", device="all")
        self.expect("报告第三名伤员的情况", "V03有回应吗？", action="status", device="all",
                    target="V03", targets=["V03"])
        self.expect("找到几名被困人员了？", "还有多少人没有回应？", action="status", device="all", subject="victims")
        self.expect("优先核查未回应人员", "先救那些没有回音的被困人员", "先处理没反应的伤员", "优先处理不回应的人",
                    "优先处理尚未回应的目标", action="prioritize", device="all")


class OptionalClassifier(unittest.TestCase):
    phrase = "二号车，仓库那边辛苦顺路看个究竟"
    env = dict(RESCUEBOT_API_KEY="dummy", RESCUEBOT_MODEL="model", RESCUEBOT_BASE_URL="https://example.invalid/v1")

    def setUp(self):
        env = patch.dict(os.environ, self.env, clear=True)
        env.start()
        self.addCleanup(env.stop)
        opener = patch.object(language.request, "build_opener")
        self.builder = opener.start()
        self.open = self.builder.return_value.open
        self.addCleanup(opener.stop)

    def respond(self, **obj):
        content = json.dumps(obj)
        body = {"choices": [{"message": {"content": content}}]}
        self.open.return_value = io.BytesIO(json.dumps(body).encode())

    def test_opt_in_and_local_precedence(self):
        self.assertTrue(language.cloud_configured())
        self.assertEqual(language.parse(self.phrase)["action"], "clarify")
        for phrase in ("判断是否急停", "不要去B区", "前往平区", "复位", "前往A区", "紧急停止", "去V33"):
            language.parse(phrase, targets=[], allow_cloud=True)
        self.open.assert_not_called()
        self.respond(action="goto")
        cmd = language.parse(self.phrase, targets=["V04"], allow_cloud=True)
        self.assertEqual(cmd, dict(action="goto", device="g2", zone="B"))
        req = self.open.call_args.args[0]
        self.assertEqual(req.full_url, "https://example.invalid/v1/chat/completions")
        data = json.loads(req.data)
        self.assertEqual(data["messages"][1], dict(role="user", content=self.phrase))
        self.assertNotIn("V04", json.dumps(data))

    def test_grounding_and_action_whitelist(self):
        for obj in ({"action": "reset"}, {"action": "estop"}, {"action": "goto", "zone": "D"},
                    {"action": "return"}, {"action": "support", "peer": "g1"}):
            self.respond(**obj)
            self.assertEqual(language.parse(self.phrase, allow_cloud=True)["action"], "clarify")
        self.respond(action="goto")
        self.assertEqual(language.parse("二号车，辛苦走一遭", allow_cloud=True)["action"], "clarify")

    def test_fail_closed(self):
        self.open.side_effect = TimeoutError("timed out")
        self.assertEqual(language.parse(self.phrase, allow_cloud=True)["action"], "clarify")
        for value in ("http://example.invalid", "https://example.invalid/?a", "file:///model", "https://a@b"):
            os.environ["RESCUEBOT_BASE_URL"] = value
            self.assertFalse(language.cloud_configured())
        os.environ["RESCUEBOT_BASE_URL"] = "http://localhost:8091/v1"
        self.assertTrue(language.cloud_configured())
        del os.environ["RESCUEBOT_API_KEY"]
        self.assertFalse(language.cloud_configured())

    def test_loopback_model_only_when_needed(self):
        url = "http://127.0.0.1:11567/"
        def predict(action, text, **data):
            payload = {"done": True, "message": {"content": json.dumps(dict(action=action, **data))}}
            self.open.return_value = io.BytesIO(json.dumps(payload).encode())
            return language.parse(text, targets=["V03"], local_url=url)
        self.assertEqual(predict("goto", self.phrase), dict(action="goto", device="g2", zone="B"))
        req = self.open.call_args.args[0]
        self.assertEqual(req.full_url, url + "api/chat")
        self.assertEqual(self.open.call_args.kwargs["timeout"], 7)
        self.assertFalse(req.has_header("Authorization"))
        self.assertEqual(self.builder.call_args.args[0].proxies, {})
        self.assertIsNone(self.builder.call_args.args[1].redirect_request(None, None, 302, "", {}, ""))
        packet = json.loads(req.data)
        self.assertFalse(packet["stream"])
        self.assertFalse(packet["think"])
        self.assertEqual(packet["model"], "qwen2.5:0.5b")
        self.assertEqual(packet["messages"][1]["content"], self.phrase)
        choices = packet["format"]["properties"]["action"]["enum"]
        self.assertEqual(set(choices), {"status", "goto", "clarify"})
        self.assertEqual(predict("support", "二号车给V03搭把手"), dict(action="support", device="g2", target="V03"))
        self.assertEqual(predict("select", "屏幕上我想看无人机拍到的东西"), dict(action="select", device="uav"))
        self.assertEqual(predict("status", "聊聊二号车的表现"), dict(action="status", device="g2"))
        for forbidden in ("reset", "estop", "return", "pause", "support", "select"):
            self.assertEqual(predict(forbidden, self.phrase)["action"], "clarify")
        self.assertEqual(predict("goto", self.phrase, zone="D")["action"], "clarify")
        self.assertEqual(predict("goto", "辛苦走一遭")["action"], "clarify")

    def test_warmup_is_a_fixed_loopback_query(self):
        self.assertFalse(language.prewarm_local("https://invalid.example"))
        self.open.assert_not_called()
        body = {"done": True, "message": {"content": json.dumps(dict(action="status"))}}
        self.open.return_value = io.BytesIO(json.dumps(body).encode())
        self.assertTrue(language.prewarm_local("http://127.0.0.1:12345"))
        packet = json.loads(self.open.call_args.args[0].data)
        self.assertEqual(packet["format"]["properties"]["action"]["enum"], ["status", "clarify"])
        self.assertEqual(self.open.call_args.kwargs["timeout"], 16)

    def test_loopback_refuses_external_addresses_and_faults(self):
        url = "http://127.0.0.1:11567"
        for bad in ("http://127.0.0.1:0", "http://127.0.0.1:65536", "http://localhost:80",
                    "http://example.invalid:11567", url + "?destination=x", url + "@example.invalid", url + "/api"):
            self.assertEqual(language.parse(self.phrase, local_url=bad)["action"], "clarify")
        for phrase in ("不要去B区", "复位", "一号车前往帝区", "现在前往平区", "紧急停止", "去未知区域侦察", "去V99"):
            language.parse(phrase, targets=[], local_url=url)
        self.open.assert_not_called()
        self.respond(action="goto")
        language.parse(self.phrase, allow_cloud=True, local_url=url)
        self.assertEqual(self.open.call_args.args[0].full_url, "https://example.invalid/v1/chat/completions")
        self.open.side_effect = [TimeoutError(), io.BytesIO(b"{"), io.BytesIO(b"[]"), io.BytesIO(b'{"done":false}')]
        for _ in range(4):
            self.assertEqual(language.parse(self.phrase, local_url=url)["action"], "clarify")


if __name__ == "__main__":
    unittest.main()
