"""Bounded Chinese commands for the simulated rescue fleet.

Only call parse() on a final, accepted commander transcript, never victim audio.
The local parser binds devices, places and known target IDs. A loopback model
or an explicitly enabled cloud classifier may resolve otherwise unknown intent.
Neither supplies IDs/coordinates, resets an interlock, or issues an emergency.
"""
from __future__ import annotations

from http.client import HTTPException
import json
import os
import re
import unicodedata
from urllib import request
from urllib.parse import urlsplit


_ZONES = {
    "A": r"西北|办公(?:大楼|楼|楼房|区|室|区域)|行政楼|写字楼|[诶欸艾哎]区",
    "B": r"东北|仓库|仓储区|危险品库|危化(?:品区|品仓|库|区)|[比毕碧必币避壁]区",
    "C": r"西南|露天(?:废墟|堆场|区)?|废墟(?:区|现场)?|瓦砾堆|[希吸晰熙溪]区",
    "D": r"东南|通道|窄巷|窄道|走廊|[帝第蒂弟滴迪低笛狄]区",
}
_DEVICES = {
    "uav": r"无人(?:飞行器|飞机|机)|飞行器|飞机|空中(?:侦察机|侦察|设备|机器人|平台|单元)|航拍机|侦察机|侦查机|飞行机器人|uav0?1?|升空|起飞|上空侦察",
    "g1": r"(?:ugv|g)0?1(?!\d)|第?0?1(?:号|台|辆)(?!人)|(?:甲车|小1|(?:车|机器人)1(?!起|下|般|直|个|遍|次|会))(?!\d)",
    "g2": r"(?:ugv|g)0?2(?!\d)|第?0?2(?:号|台|辆)(?!人)|(?:乙车|小2|车2|机器人2)(?!\d)",
}
_ALL = r"全体|所有|全部|大家|各(?:台|个|设备|机器人)|全队|全员|全局|集群|3台|1起|都(?:给我|先)?(?:停|走|回|返|开|去|继|别)"
_OTHER = r"另(?:外)?(?:1|那)?(?:个|辆|台|部|架)|另1个机器人"
_GROUND = ("g1", "g2")
_DIGITS = str.maketrans("〇零一壹幺二贰三四五六七八九", "00111223456789")
_PERSON = r"(?:(?:被困|受困|遇险|求救)(?:的)?(?:人员|者|人|群众|幸存者)|伤员|伤者|求救者|幸存者|遇险者|受困者|人员|目标|求救信号|求救点)"
_TARGET = re.compile(
    rf"(?<![a-z])(?:v|维|微|威|薇)[-]?(\d+)|(?:第)?(\d+)(?:号|位|名|个)(?:的)?{_PERSON}"
    rf"|{_PERSON}(?:编号|第|是|为)?(\d+)(?:号)?"
)
_RECENT = r"刚才|刚刚|最近发现|最后发现|新发现|最新|上1个"
_REFERENCE = r"那(?:个|位|名)(?:人|伤员|伤者|求救者|目标)|他(?:们)?(?:那|所在)|她(?:们)?(?:那|所在)|那边的伤员"
_STOP = r"急停|紧急(?:制动|刹车|停|停车)|立即停止|马上停止|马上停下|全停|停机|刹车|estop|emergencystop|^stop$"
_PAUSE = r"暂停|暂时停|停1下|停1停|停下|停车|停住|停止|原地(?:待命|等待|停)|悬停|待命|等1下|稍等|先停|停$"
_RESUME = r"继续|恢复(?:执行|行动|任务|巡|搜索|搜救|探索|工作|移动|运行)|接着(?:走|跑|找|搜|巡|探|干)|接着来|取消暂停|解除暂停|^恢复$"
_HOME = r"返航|反航|返场|返程|返还基地|返回|回(?:到|去)?(?:救援基地|基地|出发点|起点|家|营地|救援站|指挥中心|起飞点|原点|原位)|撤回|归队|回撤|撤离|收队|回来|回去|撤退|回站"
_SEARCH = r"搜救|搜索|搜寻|巡检|巡逻|巡查|侦查|侦察|探查|探索|探路|勘察|勘查|排查|扫1扫|搜1搜|找人|搜人|寻找|搜查|启动救援|开始救援|分头行动|起飞|升空|建图|搜1下|地毯式|侦搜|找1找|启动空地协同|开始空地协同|启动联合救援|展开救援|开始行动|分头搜|分开搜|散开搜|找1下|飞起来|巡航|探个路|摸排|分散行动|协同探索|展开行动|铺开搜索|查找"
_VISIT = r"去|到(?:达|访)?|前往|开往|派往|赶往|飞往|驶往|往|靠近|导航|带路|奔赴|核查|核实|确认|检查|查1下|查看|看(?:1下|看)|瞧瞧|抵达|救助|营救|接近|移动|接应|过去|跑1趟|出发|调派|派出|(?:跑|走|飞|转|绕)(?:1|个)?(?:趟|遭|圈|遍)|(?:赶|飞|开|驶|转|派)向|看1看|瞅(?:1?瞅|1眼|1下)|瞧(?:1瞧|1眼|1下)|看1眼|查1查|巡1圈|探探|调往|照看|复查"
_HELP = r"支援|援助|增援|帮助|帮忙|帮帮|协助|配合|会合|汇合|接应|送(?:1下|1点|点|些|1些)?(?:物资|补给|装备)"
_STATUS = r"状态|情况|进度|怎么样|如何|汇报|报告|电量|剩余|续航|在哪|哪儿|哪里|多少|几个|几名|几位|几人|了吗|了没|位置是|位置呢|位置[?？]|有谁|哪个|哪些|哪位|哪台|谁在|谁还|谁没|谁有|忙什么|干什么|叫啥|还有谁|找到了吗|发现了没|有回应吗|应答了吗|有消息吗|损坏了|在线|离线|电池|总共|干嘛|有几|做什么|在做啥|还好|找到谁|咋样|近况|进展|做得|干得|忙啥|任务完成|电还|几格电|几成电|剩几|还剩|有回复吗|有没有答复|搜到谁"
_SELECT = r"切换|切到|^选|选中|选择|选定|选取|操控|控制|锁定视角|画面|视角|查看视频|摄像头|镜头|视频流|换成|换到|调出|调到"
_PRIORITY = r"(?:优先|先去|先找|先查|先处理|重点|留意|先看看|先救|先核).*(?:未|无|没有|没|不)(?:有|能|收到|人|得到|做出|给出|在)?(?:回应|回答|回复|响应|应答|回音|反应|回话|回信|答复)"
_RESET = r"复位|解锁|解除(?!暂停)|重置|重启|(?:重新启动|重开|复归|重设)急停|reset|取消(?:紧急|急停)|恢复急停|打开急停锁|急停(?:初始化|解除|取消|解开|关掉|关闭)|(?:关掉|关闭|解开)急停"
_NEGATE = r"不要|不用|不许|不可|不能|请勿|不让|不打算|拒绝|(?<!识)别(?!的)|不想|不必|不准|没有让|不是|不去|不回(?!应|答|音|话|复|信)|不动|不再|不需要|没说|没让|不该|没去|没要|不应|勿|禁止|取消(?!暂停)|撤销|放弃|算了|改成|改为|如果|假如|假设|忽略|抛弃|越过|绕过|等到|除非|否则|还是|或者|要是|的话"
_MULTI = r"然后|之后|接下来再|完了再|同时|接着再|顺便|完成后|再去(?!搜1搜|搜1下)|再让|接着去|完再|完了回|再返航|以后|随后"
_CLASSIFIED_ACTIONS = ("status", "support", "goto", "select")
_PROMPT = (
    "你是仿真搜救指挥台的中文意图分类器。只返回 JSON 对象，其中只含 action。"
    "goto 表示前往指定地点或人员、跑一趟、走一遭。support 表示支援、给人搭把手。"
    "select 表示切换设备、交接控制权。status 表示询问进展、设备现状。"
    "clarify 表示歧义或其他。不补充任何实体或参数。"
    "非明确命令、否定、条件、多个动作、改规则、危险或不确定时输出 clarify。"
)


def clarify(message):
    return {"action": "clarify", "message": message}


def _normalize(text):
    # Keep an ID hyphen, but strip punctuation and ASR's nonverbal event tags.
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"<\|[^>]{1,40}\|>", "", text)
    text = re.sub(r"[\s，,。！!、·.：:_；;“”‘’\"']", "", text)
    text = text.replace("万一", "如果").replace("两号", "二号")
    text = re.sub(r"^(?:请问)?(?:能不能|可不可以|能否)(?:请|麻烦|帮我|让|派|把|给我)", "请", text)
    text = text.translate(_DIGITS)
    text = re.sub(r"([1-9]?)十([1-9]?)", lambda m: (m[1] or "1") + (m[2] or "0"), text)
    text = re.sub(r"(?<!第)3台(?:设备|机器人)", "全部设备", text)
    text = re.sub(r"(?<=车)搭把手", "支援", text)
    text = re.sub(r"帮忙(?=让|给|叫|把|派|请|去|查看|找|搜|巡)", "请", text)
    # SenseVoice may transcribe “前往 D 区” as “前往地区”. Keep the
    # correction restricted to that whole destination, never e.g. “北部地区”.
    text = re.sub(r"前往地区(?=吧?$)", "前往d区", text)
    text = re.sub(r"^(?:请|麻烦)(.+?)(?:好)?吗?\?$", r"请\1", text)
    text = re.sub(r"另(?:外)?1(?=台|辆|个|架)", "另", text)
    text = re.sub(r"(?:1(?:号|台|架)无人机|无人机1号)", "无人机", text)
    text = re.sub(r"(?:大家|都|所有设备|全部|全体)(?:别动|不要动|不要移动|原地不动)(?:吧|了)?$", "全局急停", text)
    text = re.sub(r"(?<!不)(?:别动|不要动|不要移动|原地不动)(?:吧|了)?$", "暂停", text)
    text = re.sub(r"(?:ugv|uav|[gv])-(?=\d)", lambda m: m[0][:-1], text)
    text = re.sub(r"(?<!\d)([12])(?:浩|耗|好)(?=车|机器人|机器|机|小车|设备|地面)", r"\1号", text)
    return text


def _cloud_settings():
    key = os.environ.get("RESCUEBOT_API_KEY") or os.environ.get("OPENAI_API_KEY")
    model = os.environ.get("RESCUEBOT_MODEL")
    url = os.getenv("RESCUEBOT_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    if not key or not model or not key.strip() or not model.strip():
        return None
    try:
        endpoint = urlsplit(url)
        local = endpoint.scheme == "http" and endpoint.hostname in ("127.0.0.1", "localhost", "::1")
        if (not endpoint.hostname or (endpoint.scheme != "https" and not local)
                or endpoint.username is not None or endpoint.query or endpoint.fragment):
            return None
    except ValueError:
        return None
    return url + "/chat/completions", model.strip(), key.strip()


def cloud_configured():
    """Whether a text classifier is configured. parse still requires allow_cloud=True."""
    return _cloud_settings() is not None


class _DirectOnly(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _messages(text):
    return [{"role": "system", "content": _PROMPT}, {"role": "user", "content": text}]


def _decode_intent(content):
    result = json.loads(content)
    if isinstance(result, dict) and set(result) == {"action"} and result["action"] in _CLASSIFIED_ACTIONS:
        return result["action"]
    return None


def _local_intent(text, local_url, choices, *, timeout=7):
    """Constrain Ollama to a literal loopback address, no proxy or redirects."""
    if not isinstance(local_url, str):
        return None
    host = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/?", local_url)
    if not host or int(host[1]) > 65535:
        return None
    packet = {
        "model": "qwen2.5:0.5b", "messages": _messages(text),
        "stream": False, "think": False, "keep_alive": "2m",
        "format": {
            "type": "object", "additionalProperties": False, "required": ["action"],
            "properties": {"action": {"type": "string", "enum": [*choices, "clarify"]}},
        },
        "options": {"temperature": 0, "num_predict": 20, "num_ctx": 1024,
                    "num_thread": 2, "num_batch": 64, "num_gpu": 0},
    }
    try:
        req = request.Request(local_url.rstrip("/") + "/api/chat",
                              data=json.dumps(packet, ensure_ascii=False).encode(),
                              headers={"Content-Type": "application/json"})
        opener = request.build_opener(request.ProxyHandler({}), _DirectOnly())
        with opener.open(req, timeout=timeout) as response:
            body = json.loads(response.read(32768))
        if body.get("done") is True:
            return _decode_intent(body["message"]["content"])
    except (OSError, HTTPException, ValueError, TypeError, KeyError, AttributeError):
        pass
    return None


def prewarm_local(local_url, *, timeout=16):
    """Optional desktop startup probe. Only a fixed status query is used."""
    return _local_intent("请报告现在的设备状态。", local_url, ("status",), timeout=timeout) == "status"


def _cloud_intent(text):
    cfg = _cloud_settings()
    if not cfg:
        return None
    url, model, key = cfg
    packet = {
        "model": model, "temperature": 0, "response_format": {"type": "json_object"},
        "messages": _messages(text),
    }
    try:
        req = request.Request(url, data=json.dumps(packet).encode(), headers={
            "Authorization": "Bearer " + key, "Content-Type": "application/json"})
        with request.build_opener(_DirectOnly()).open(req, timeout=4) as response:
            body = json.loads(response.read(32768))
        return _decode_intent(body["choices"][0]["message"]["content"])
    except (OSError, HTTPException, ValueError, TypeError, KeyError, IndexError):
        pass
    return None


def _entities(s, patterns):
    """Find each distinct entity once, in spoken order."""
    found = {}
    for code, pattern in patterns.items():
        match = re.search(pattern, s)
        if match:
            found[code] = match.start()
    return sorted(found, key=found.get)


def _support(text, devices, selected, target):
    """Distinguish '二号支援一号' from '一号需要二号支援'."""
    match = re.search(_HELP, text)
    if len(devices) == 2:
        donor, peer = devices
        if donor in _GROUND and re.search(r"需要|请求|呼叫|等着|等待|缺少|没电|受阻|被困|受损|出了故障", text[re.search(_DEVICES[donor], text).end():]):
            donor, peer = peer, donor
    elif target:
        donor, peer = (devices or [selected])[0], None
    elif len(devices) == 1:
        named = devices[0]
        first = re.search(_DEVICES[named], text)
        if match and (first.start() > match.start() or re.search("需要|请求|呼叫|等待", text[first.end():])):
            peer = named
            donor = selected if selected in _GROUND and selected != peer else ("g2" if peer == "g1" else "g1")
        elif re.search(r"它|这台|另", text):
            donor, peer = named, selected
        else:
            return clarify("请说清要支援哪一辆车，或报出被困人员编号。")
    elif re.search(_OTHER, text) and selected in _GROUND:
        donor, peer = ("g2" if selected == "g1" else "g1"), selected
    else:
        return clarify("请说“二号机器人支援一号机器人”，或指定已发现的人员编号。")
    if donor not in _GROUND or peer == donor or (peer is not None and peer not in _GROUND):
        return clarify("请指定两台不同的地面车完成支援。")
    return {"action": "support", "device": donor, **({"target": target} if target else {"peer": peer})}


def parse(text: str, selected="g1", targets=None, allow_cloud=False, local_url=None, focus="") -> dict:
    """Classify one utterance. Supply known IDs in chronological order, [] when none."""
    if not isinstance(text, str) or not text.strip() or len(text) > 300:
        return clarify("请一次说一条简短指令。")
    s = _normalize(text)
    if not re.search(r"[0-9a-z\u4e00-\u9fff]", s):
        return clarify("没有听清有效指令，请再说一次。")
    seen = [t.upper() for t in (targets or []) if isinstance(t, str) and re.fullmatch(r"v\d+", t, re.I)]
    if re.search(_RESET, s):
        return clarify("语音不能解除急停。请确认安全后在面板上人工复位。")
    pause = bool(re.search(_PAUSE, s))
    urgent = bool(re.search(_STOP, s) or re.search("都别动|全体别动|所有设备别动", s)
                  or re.search(_ALL, s) and re.search(r"停(?:止|下|住|车|机|掉|$)", s) and "暂停" not in s)
    if urgent and re.search(
        r"(?:不要|别|不许|不必|不用|勿|禁止|取消|不准|不想|不能|不是|没说|没让|不急|不该|不执行|无需|不应|不需要|如果|假如|假设|要是|是不是|是否|怎么|如何|什么是|模拟|测试|说过)"
        r".{0,14}(?:停|制动|刹车)|(?:急停|停止|制动|刹车)(?:了吗|是|状态|什么意思|了没|吗|键|按钮|怎么|原因|为什么)", s
    ):
        return clarify("急停指令不明确。需要立即停机时请直接说“全局急停”或点击红色急停。")
    if urgent:
        return {"action": "estop", "device": "all"}
    if re.search(_NEGATE, s):
        return clarify("包含条件、否定或改口。请只说要执行的动作。")
    if re.search(r"明天|稍后|待会|等会|等1会|\d+(?:秒|分钟|小时)后|等.{0,9}再", s):
        return clarify("不支持定时或条件任务，请在准备好时再说。")
    if re.search(_MULTI, s):
        return clarify("请一次下达一个任务，完成后再发下一条。")
    if re.search(r"坐标|\d米|米[远外]|向前|向后|速度|转速|每秒|cmdvel|[xy]=|[上下左右]转", s):
        return clarify("请使用已知区域或人员编号，语音不能直接控制坐标或速度。")
    if re.search(r"带回|送往|送去|送回|抬上|背回|搬运|转运|救出来|运回", s):
        return clarify("当前只支持搜索、核查与支援，请安排人工转运。")

    # Only complete, unambiguous orders. Never downgrade a malformed new order
    # to a generic "start", "goto" or LLM intent.
    if re.search(r"集结|紧急救援|低空|推|清障", s):
        cmd = re.sub(r"^(?:请|麻烦)?(?:让|派)?", "", s).removesuffix("吧")
        if re.fullmatch(r"(?:全队|全体|全部设备)(?:立即|执行|开始)?紧急救援", cmd):
            return dict(action="rally", units="g1,g2,uav")
        if re.fullmatch(r"(?:全体|全队|全部设备)集结到(?:中央|中心|十字|10字)?路口", cmd):
            return dict(action="muster", units="g1,g2,uav", x=0., y=0.)
        p = re.fullmatch(r"(?:无人机|侦察机|uav)低空巡逻(?:([abcd诶比希迪])区|全园区)?", cmd)
        if p:
            if not p[1]:return dict(action="patrol")
            zone = "ABCD"["诶比希迪".index(p[1])] if p[1] in "诶比希迪" else p[1].upper()
            x, y = (-24. if zone in "AC" else 0.), (0. if zone in "AB" else -19.)
            return dict(action="patrol", zone=zone, x0=x, y0=y, x1=x+24., y1=y+19.)
        p = re.fullmatch(r"(?:([12])号(?:搜救)?车)?(?:把|将)?(?:障碍物?|路障)?h-?([0-9]{2})推开", cmd)
        if p and 12 <= int(p[2]) <= 44:
            result = dict(action="clear", target="H"+p[2])
            if p[1]:result["device"]="g"+p[1]
            return result
        return clarify("请明确队伍、巡逻区域或障碍编号，例如“把 H12 推开”。")

    # Extract people first so that “二号被困人员” is never a device selection.
    people = []
    def collect(match):
        digits = next(g for g in match.groups() if g is not None)
        code = f"V{int(digits):02d}"
        if code not in people:
            people.append(code)
        return "@"

    s = _TARGET.sub(collect, s)
    if len(people) > 1:
        return clarify("请指定一名被困人员。")
    target = people[0] if people else None
    if target and (target == "V00" or (targets is not None and target not in seen)):
        return clarify(f"尚未发现 {target}，请先搜索或选择台账中的目标。")
    if not target and re.search(_RECENT, s) and re.search(_PERSON + r"|那个人|那位|那里|那边|的那?个?人", s):
        if not seen:
            return clarify("还没有发现人员，无法确定刚才的目标。")
        target = seen[-1]
    pronoun = re.search(r"(?<!其)(?:他|她)(?!人|的车)|这(?:个|位|名)(?:人|目标|伤员|伤者)|选中的?(?:人|目标|伤员)|当前目标", s)
    if not target and (pronoun or re.search(_REFERENCE,s)) and focus:
        if focus not in seen:
            return clarify("选中的目标已失效，请在台账重新选择人员。")
        target = focus
    if not target and (pronoun or re.search(_REFERENCE, s)):
        if len(seen) != 1:
            return clarify("请说出人员编号，例如“三号被困人员”。")
        target = seen[0]

    devices = _entities(s, _DEVICES)
    whole = bool(re.search(_ALL, s))
    if re.search(r"(?<!\d)0?(?:[3-9]|[1-9]\d+)(?:号|台|辆)|(?:g|ugv|机器人|车)0?(?:[3-9]|[1-9]\d+)|uav0?(?:[2-9]|[1-9]\d+)", s):
        return clarify("当前只有一号车、二号车和一架无人机。")
    if re.search(r"(?<!第)(?:[12]|两)(?:台|辆)(?:地面)?(?:机|车|小车|设备|救援车|探测车)", s):
        return clarify("请按编号指定一号车或二号车，或说“所有设备”。")
    if len(devices) > 2 or (len(devices) > 1 and (target or not re.search(_HELP, s))):
        return clarify("请指定一台设备，或明确说“所有设备”。")
    if whole and devices:
        return clarify("同时听到了单台和全体指令，请明确范围。")
    if not devices and re.search(_OTHER, s) and not re.search(_HELP, s):
        if selected not in _GROUND:
            return clarify("请指定一号车或二号车。")
        devices = ["g1" if selected == "g2" else "g2"]
    device = "all" if whole else (devices or [selected])[0]
    if device == "uav" and re.search(r"地面(?:车|机|搜索|设备)|小车|救援车", s):
        return clarify("请按编号指定地面车，或明确选择无人机。")
    if device not in ("uav", "g1", "g2", "all"):
        return clarify("请先选择要操作的设备。")

    zones = _entities(s, {z: pattern + rf"|(?<![a-z]){z.lower()}(?![a-z])" for z, pattern in _ZONES.items()})
    if len(zones) > 1 or (zones and (target or len(devices) > 1)):
        return clarify("听到了多个目的地，请只指定一个区域或一名人员。")
    zone = zones[0] if zones else None
    if re.search(r"(?<![a-z])[e-z]区|(?:[零\d]|未知)号?区|平区|地区$", s):
        return clarify("区域不明确。请说西北办公楼、东北仓库、西南废墟或东南通道。")
    if not zone and re.search(r"(?:东|西|南|北)(?:边|侧|面|方|区|部)|(?:前往|飞往|去|巡视|巡检|侦察).{0,5}区", s):
        return clarify("请补充方向或地标。西北是 A 区，东北是 B 区，西南是 C 区，东南是 D 区。")

    # Questions and mode changes cannot silently turn into movement.
    scope = device if devices or re.search(r"当前(?:选中|设备|机器人|车辆)|选中|这台|它|该车|这辆", s) else "all"
    query = {"action": "status", "device": scope}
    if target:
        query["target"] = target
    elif re.search(_PERSON + r"|几个人|多少人|几人|几名|几位|未回应|没回应|有谁|哪些人", s):
        query["subject"] = "victims"
    ask = s.replace("情况", "") if (zone or target) and re.search(r"去|前往|开往|派往|赶往|飞往|到|派出|驶往", s) else s
    status = re.search(_STATUS, ask) or re.search(
        r"有没有|曾经|已经|之前|昨天|去过|去没去|到了|到没到|返航了|正在|是否|还在.{0,6}吗|(?:没有|了没|没去|去没)[?]?$", s
    )
    priority = bool(re.search(_PRIORITY, s))
    help_requested = bool(re.search(_HELP, s))
    returning = bool(re.search(_HOME, s))
    resume = bool(re.search(_RESUME, s))
    if "取消暂停" in s or "解除暂停" in s:
        pause = False
    search = bool(re.search(_SEARCH, s))
    visit = bool(re.search(_VISIT, s))
    choose = bool(re.search(_SELECT, s))
    if status or (s.endswith("位置") and (not visit or "查看" in s)):
        return query
    if re.search(r"为什么|怎么|可不可以|能否|要不要|该不该|是不是|[吗么?]$", s) and not re.search(r"能不能帮我|麻烦|请帮我", s):
        return clarify("请直接说出操作，例如“让一号车去办公楼”。")
    if sum((pause, returning, resume)) > 1 or ((pause or returning) and (zone or target or help_requested)):
        return clarify("我听到了不止一条操作，请分开说。")
    if pause:
        return {"action": "pause", "device": device}
    if returning:
        return {"action": "return", "device": device}
    if resume and not zone and not target and not help_requested:
        return {"action": "resume", "device": device}
    if priority and not zone and not target:
        return {"action": "prioritize", "device": device if devices else "all"}
    if choose and devices and not (zone or target or help_requested or search):
        return {"action": "select", "device": device}
    if help_requested and not zone:
        return _support(s, devices, selected, target)
    if target or zone:
        if whole or device == "all":
            return clarify("请指定一台设备前往，其他设备可以继续搜索。")
        if visit or search or help_requested:
            return {"action": "goto", "device": device, **({"zone": zone} if zone else {"target": target})}
    if search and not (zone or target):
        if re.search(r"(?<!全)(?:区域|某地|这里|那里|附近|那边|这边)", s):
            return clarify("请指定搜索区域，例如“无人机去东北仓库侦察”。")
        return {"action": "start", "device": scope}
    if local_url or allow_cloud is True:
        # All parameters come from explicit local entities. The model may
        # select just one intent from the set that is valid in this context.
        options = {"status": query}
        if devices and not (target or zone):
            options["select"] = {"action": "select", "device": device}
        if (zone or target) and device != "all":
            options["goto"] = {"action": "goto", "device": device,
                               **({"zone": zone} if zone else {"target": target})}
        if target and device in _GROUND:
            options["support"] = {"action": "support", "device": device, "target": target}
        if allow_cloud is True and cloud_configured():
            action = _cloud_intent(text)
        else:
            action = _local_intent(text, local_url, options)
        if action in options:
            return options[action]
    return clarify("没有听清具体任务。可以说“开始联合搜救”“让二号车去东北仓库”或“报告电量”。")
