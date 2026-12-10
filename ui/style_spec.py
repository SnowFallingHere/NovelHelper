"""UI 样式规格：字号阶 / 圆角阶 / 间距阶的单一来源。

业务代码不再直接写 font-size、border-radius 的字面量，
统一引用本模块常量（颜色仍走主题 token）。新增取值需先在此登记，
否则视为样式违规。
"""

# ── 字号阶（6 档，覆盖全站文字层级）──
# 11 徽标/角标 · 13 次要文字/表格 · 14 正文 · 16 小标题/表单
# 18 区块标题/大数字 · 22 页面主标题
TYPE_XS = 11
TYPE_SM = 13
TYPE_BASE = 14
TYPE_MD = 16
TYPE_LG = 18
TYPE_XL = 22

TYPE_SCALE = (TYPE_XS, TYPE_SM, TYPE_BASE, TYPE_MD, TYPE_LG, TYPE_XL)

# ── 圆角阶（4 档，与主题 token 对齐）──
# 4 徽标/菜单项 · 6 输入框/按钮/下拉 · 8 标签页/胶囊 · 12 卡片/弹层
RADIUS_SM = 4
RADIUS_CTRL = 6
RADIUS_TAB = 8
RADIUS_CARD = 12

RADIUS_SCALE = (RADIUS_SM, RADIUS_CTRL, RADIUS_TAB, RADIUS_CARD)

# ── 间距阶（8 网格，4 为半格）──
SPACE_XS = 4
SPACE_SM = 8
SPACE_MD = 12
SPACE_LG = 16
SPACE_XL = 24

SPACING_SCALE = (SPACE_XS, SPACE_SM, SPACE_MD, SPACE_LG, SPACE_XL)
