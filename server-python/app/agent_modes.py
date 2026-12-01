PROFILES = {
    "GENERAL": ("", "", "", []),
    "LEARNING": (
        "按知识主题而非时间顺序拆解任务,覆盖核心概念、原理与易混点。",
        "在结论之外,额外产出以下产物段落:key=outline 知识点大纲、key=keypoints 重点难点、key=quiz 自测题(每题附答案)、key=pitfalls 易错点。",
        "额外检查:知识点是否成体系、讲解是否有跳步、自测题是否覆盖核心概念。",
        ["outline", "keypoints", "quiz", "pitfalls"],
    ),
    "REVIEW": (
        "把目标拆成对每个主要论点的可验证审查项。",
        "在结论之外,额外产出以下产物段落:key=fallacies 逻辑漏洞、key=exaggerations 夸大表述、key=omissions 遗漏点、key=doubtful 存疑结论(附理由)。",
        "以更严格的门槛质疑:论据是否充分、有无偷换概念、结论是否被证据支持;证据不足时必须判定不通过。",
        ["fallacies", "exaggerations", "omissions", "doubtful"],
    ),
    "CREATION": (
        "围绕'可发布资产'拆解:定位爆点、可切片段落与传播钩子。",
        "在结论之外,额外产出以下产物段落:key=highlights 爆点片段(每条含起止时间戳)、key=titles 备选标题、key=intro 简介文案、key=script 口播脚本要点。",
        "检查每个爆点是否有真实时间戳支撑、文案是否贴合视频实际内容,不得虚构。",
        ["highlights", "titles", "intro", "script"],
    ),
}
