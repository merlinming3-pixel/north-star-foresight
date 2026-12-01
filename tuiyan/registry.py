"""登记表:参数只在确认问题时定一次,之后所有角色从这里取值。"""
from datetime import date
from pathlib import Path

from .common import checklist, framework, load_json, save_json, date_key

REQUIRED = ["问题原文", "地区", "参照国", "截止日", "时间窗", "成败标准", "档位"]


def decide_mode(cutoff, window_end, model_cutoff):
    """按日期判定记忆模式(运行 / 回测 / 灰色区)。灰色区按回测对待。"""
    c, w, m = date_key(cutoff), date_key(window_end), date_key(model_cutoff)
    if c >= m:
        return "运行"
    if w <= m:
        return "回测"
    return "灰色区"


def create(run_dir, **fields):
    fw = framework()
    missing = [k for k in REQUIRED if not fields.get(k)]
    if missing:
        raise ValueError(f"登记表缺字段: {missing}")
    # L1.9:参照国只选一个(同一类东西在另一套制度和市场里的样子);全球头部另列(L2.12)
    refs = [fields["参照国"]] if isinstance(fields["参照国"], str) else list(fields["参照国"])
    refs = [str(x).strip() for x in refs if str(x).strip()]
    if len(refs) != 1:
        raise ValueError(f"参照国只选一个(L1.9),现在是 {refs};别国的头部公司放进清单的'全球头部'")
    fields = {**fields, "参照国": refs}
    window = str(fields["时间窗"])
    end_year = window.replace("–", "-").split("-")[-1].strip()
    mode = decide_mode(fields["截止日"], f"{end_year}-12-31", fw["模型知识截止日"])
    name = fields.get("核对表") or fw.get("默认核对表", "消费大类")
    checklist(name)  # 名字不对就在登记时报错
    reg = {
        **fields,
        "核对表": name,
        "模式": fields.get("模式") or mode,
        "按日期判定的模式": mode,
        "六个面": fw["六个面"],
        "停止条件": {
            "范围": f"一轮新增的高、中相关类别少于已有类别的 {int(fw['类别饱和阈值']*100)}%",
            "每格": f"达标 / 查无 / 不可达;每格最多尝试 {fw['每格最多尝试']} 次,有新线索可重开",
            "结论": "一轮补查后没有形态的成败、类型、可信度变化,也没有新形态;或没有可派的格子",
        },
        "清单饱和": f"连续两份清单新增类别少于 {int(fw['清单饱和阈值']*100)}%",
        "登记日期": date.today().isoformat(),
    }
    if reg["模式"] == "运行" and mode != "运行":
        raise ValueError("按日期这是回测或灰色区,不能登记为运行模式")
    save_json(Path(run_dir) / "registry.json", reg)
    return reg


def load(run_dir):
    reg = load_json(Path(run_dir) / "registry.json")
    if reg is None:
        raise FileNotFoundError(f"{run_dir} 没有 registry.json,先运行 init")
    return reg
