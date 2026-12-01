"""角色说明:模板 + 登记表,程序填入,派发前机械比对。说明从不手写。"""
import json
import re
from pathlib import Path

from .common import TEMPLATES

CHECK_KEYS = ["问题原文", "地区", "截止日", "时间窗", "模式"]
PLACEHOLDER = re.compile(r"\{([\w×·]+)\}")
# 带上登记模块的判断类说明
TASK_TEMPLATES = {"deducer.md", "revise.md", "revise_supplement.md", "critic.md", "second_order.md", "list_retriever.md", "report.md",
                  "custom_deducer.md", "custom_critic.md", "reviewer.md"}


def _value(v):
    if isinstance(v, list):
        return "、".join(map(str, v))
    if isinstance(v, dict):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


BACKTEST = ("回测", "灰色区")

# 记忆边界按模式分写(v3 L0.17、L0.18、L4.17、L4.19、L4.20、L4.21);由 {记忆边界} 占位符按登记的模式自动填
_MEMORY = {
    ("检索", True): """- 本次是回测或灰色区:站在截止日 {截止日},只收录发生在截止日或之前的事实;截止日后发布的资料只能证明截止日以前的事实,标"事后资料:是"(不计来源数,不能作主依据)。
- 不写截止日以后才发生的事、才出现的公司或产品、才公布的数字;不写"后来成为……"。
- 你对截止日以后历史的记忆不能当证据,也不能用来挑选检索方向。**检索词里的具名词(公司、产品、品牌、机构、法规名)和数字,必须能在本任务单或你已读到的截止日以前资料里找到原文**;找不到的(哪怕你觉得相关)删掉,改用品类或行业的通用说法去搜。
- 报告里写"具名词出处":检索词里每个任务单没有的具名词和数字,写出处(之前读到它的网址或卡片 id);来自记忆的照实写"记忆"。程序会逐一比对,写"记忆"或先写数字再搜的算高嫌疑(只标记不阻止)。
- 报"新方向"必须附截止日以前那份资料的链接和发布日期;不要因为"知道它后来成功"去报方向。
- 时效以截止日为准:数字取截止日时已公布的最新一期;带数值的卡写"数据期""发布频率""最新一期核对"(事件卡发布频率写"一次性")。""",
    ("检索", False): """- 本次是运行模式:截止日 {截止日} 就是现在。模型自身知识只到 {模型知识截止日},此后到截止日的情况一律靠检索。
- 记忆可以用来定检索方向:检索词可以凭记忆用公司名、机构名、法规名和数字,以搜得准为先;不用写"具名词出处",程序不比对、不标嫌疑。
- **写进卡片的事实只能来自检索到的资料**,并注明来源;记忆不能当事实,也不能推翻检索到的证据;现状一律先检索确认。
- 报"新方向"不要求附截止日以前的链接,但要写明是从哪份资料或什么线索看到的。

## 时效(运行模式必守)
- 站在截止日预测未来,**每个数字都要找最新一期**:先确认这类数据的发布频率(日、周、月、季、半年、年、多年),再找截止日前已公布的最新一期;找到旧一期时,再用一次检索确认有没有更新的。年度报告和年度调查:当年版通常已发布的(如截止日在下半年),先查当年版。
- **同一指标有更高频率的,用高频的最新一期**:有月度序列就不用年度平均,有季度就不用年度。
- **日更或实时的数**(汇率、利率、价格、股价、市值)取截止日当天或最近一个交易日,写明日期和发布机构(例如人民币汇率中间价取外汇交易中心或央行公告,新华网等每日原样转载亦可)。不得用月均或年均旧数代替。
- 带数值的卡写三个字段:"数据期"(数字所指的那一期)、"发布频率"、"最新一期核对"(在哪里、哪天查的,最新一期是哪一期;就是这一期写"最新一期即此")。事件卡(法规签署、融资、并购公告、产品发布)发布频率写"一次性",只要发生时间。程序按发布频率判断是不是最新一期:不是、又没写明原因的打回。
- 不是最新一期的(尚未发布 / 已停止披露 / 只有第三方测算 / 网站不可达),"最新一期核对"写明原因和最新一期是哪一期;只作历史对照的写"历史对照"。
- 最新一期要密钥、付费、登录或网站屏蔽程序才能取到的,不绕过(L4.26),写进报告"需协助"(来源、网址、为什么需要、格子或卡、阻碍、建议用户怎么帮),程序汇总成需协助数据清单交用户。""",
    ("二阶", True): """- 本次是回测或灰色区:只能使用截止日 {截止日} 以前可知的信息;你对之后历史的记忆不能当证据,也不能用来挑选候选。记忆既不能抬高也不能压低判断。
- 候选名用描述性名称,不用截止日以后才出现的公司或产品名。
- 检索词只能来自任务单、卡片和清单;具体公司名或数字若来自你的记忆,不放进检索词。新卡只收截止日以前发生的事实。""",
    ("二阶", False): """- 本次是运行模式:截止日 {截止日} 就是现在;模型自身知识只到 {模型知识截止日},此后到截止日的情况一律靠检索。
- 记忆可以用来定方向、提候选(标"AI 背景知识"),候选名可以用真实的公司或产品名;检索词可以凭记忆用公司名、机构名、法规名和数字。
- **写进卡片的事实只能来自检索到的资料**;"苗头卡片"只能引卡(已有卡或你新写的卡),记忆不能当苗头,也不能推翻检索到的证据。记忆既不能抬高也不能压低判断。""",
}
_MEMORY_ROLE = {"retriever.md": "检索", "verifier.md": "检索", "updater.md": "检索", "second_order.md": "二阶"}


def _derived(template_name, text, values):
    """模板里用到、调用方没给的派生占位符:{记忆边界}(按模式)、{可用工具}(工具库摘录,v3 L4.28)、{模型知识截止日}。"""
    from .common import framework
    from . import tools
    out = {}
    if "模型知识截止日" not in values:
        out["模型知识截止日"] = framework().get("模型知识截止日", "")
    if "{记忆边界}" in text and "记忆边界" not in values:
        role = _MEMORY_ROLE.get(template_name, "检索")
        known = {**values, **out}
        # 派生文字里的 {截止日} 等先填好(主替换只走一遍)
        out["记忆边界"] = PLACEHOLDER.sub(lambda m: _value(known[m.group(1)]) if m.group(1) in known else m.group(0),
                                      _MEMORY[(role, values.get("模式") in BACKTEST)])
    if "{可用工具}" in text and "可用工具" not in values:
        out["可用工具"] = tools.for_registry(values)
    return out


def render(template_name, registry, extra=None):
    """返回 (说明文本, 问题列表)。问题非空时不得派发。"""
    text = (TEMPLATES / template_name).read_text(encoding="utf-8")
    values = {**registry, **(extra or {})}
    values.update(_derived(template_name, text, values))
    # {卡片格式} 等以 文件: 开头的值,插入模板目录下对应文件的内容
    for k, v in list(values.items()):
        if isinstance(v, str) and v.startswith("文件:"):
            values[k] = (TEMPLATES / v[3:]).read_text(encoding="utf-8")
    out = PLACEHOLDER.sub(lambda m: _value(values[m.group(1)]) if m.group(1) in values else m.group(0), text)
    # 登记时用户确认的附加要求(registry"任务")要传到判断类角色(第三份正式报告 复盘:正式推演说明漏带)
    task = _value(registry.get("任务") or "").strip()
    if task and template_name in TASK_TEMPLATES and "- 登记模块(" not in out:
        out = re.sub(r"(## 任务参数[^\n]*\n(?:- [^\n]*\n)+)",
                     lambda m: m.group(1) + f"- 登记模块(登记表'任务',用户确认的附加要求,照做):{task}\n", out, count=1)
    problems = []
    left = PLACEHOLDER.findall(out)
    if left:
        problems.append(f"未填占位符: {sorted(set(left))}")
    for k in CHECK_KEYS:
        if k in registry and _value(registry[k]) not in out:
            problems.append(f"登记表参数未原样出现在说明里: {k}")
    return out, problems


def write(run_dir, template_name, out_name, registry, extra=None):
    text, problems = render(template_name, registry, extra)
    if problems:
        raise ValueError(f"{out_name} 不派发: {problems}")
    p = Path(run_dir) / "briefs" / out_name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def echo_check(output_obj, registry):
    """v3 L1.5:角色输出里的'回显参数'必须写全、和登记表一致。返回问题列表(空 = 通过):
    没写回显参数 → ["缺回显参数"];缺键 → "缺键:地区";值不一致 → 键名本身(与旧写法兼容)。
    登记表没有的键不要求回显。"""
    echo = output_obj.get("回显参数") if isinstance(output_obj, dict) else None
    if not isinstance(echo, dict) or not echo:
        return ["缺回显参数"]
    keys = [k for k in CHECK_KEYS if k in registry]
    return ([f"缺键:{k}" for k in keys if k not in echo] +
            [k for k in keys if k in echo and _value(echo[k]) != _value(registry.get(k))])
