# 嘉力创 SMT 贴片方案：自己要采购的元器件清单

本方案把 PCB 交给嘉力创（JLCPCB）打样并贴片。贴片料由嘉力创按 BOM 从 LCSC 现货库直接采购贴装（你不需要单独买），**你需要自己采购的是下表三部分**：

1. **寄料件**（J1/J2/SW1）：嘉力创库里没有，需要你买好后随订单寄给嘉力创，或选择"客户供料"通道；
2. **插件（THT）连接器**（J3/J5/J6/J7/J8）：默认订单不贴插件。两种处理方式任选：选"双面 SMT+插件"全包报价（用 `manufacture/jlcpcb/` 的 full-assembly BOM/CPL），或自己买回来手焊（推荐，就 6 个连接器）；
3. **板外配件**：M5Stack 主控、舵机、螺丝包等（见第 4 节）。

下单文件与流程见 [pcb/m5-pantilt-v1.0/manufacture](../pcb/m5-pantilt-v1.0/manufacture/README.md)。

> 图片来自 LCSC 产品页，存放于本仓库 `images/components/`。"淘宝搜索"给出的是精确关键词搜索链接（淘宝商品链接会失效，无法长期维护）；M5Stack 产品建议优先在其官方淘宝店购买。

## 1. 寄料件（必须自购，寄给嘉力创）

| 图片 | 位号 | 采购规格 | 单板数量 | — | 购买链接 |
|---|---|---|---:|---|---|
| （待补实物图<br>按规格核对） | J1 | 2×15 P2.54mm **贴片（SMD）双排排针**，垂直安装于底面（Bottom），焊盘中心 x=±2.525mm、焊盘 3.15×1mm，触点行距 2.54mm。插针高度需匹配 M-BUS 叠高（尚未最终确认，下单前用 3D 打印机身试装核对）<br>⚠️ 单排 THT 排针不可用（曾出现替代料 C2337 错选为单排直插） | 1 | — | [淘宝搜索](https://s.taobao.com/search?q=2x15P%20%E8%B4%B4%E7%89%87%E6%8E%92%E9%92%88%202.54mm%20%E5%8F%8C%E6%8E%92) |
| （待补实物图<br>按规格核对） | J2 | 2×15 P2.54mm **贴片（SMD）双排排母**，垂直安装于顶面（Top），焊盘中心 x=±2.52mm、焊盘 3×1mm。排母高度需与 J1 插针配合并匹配机身叠高<br>（M5Stack Core 与底板对插的核心连接器） | 1 | — | [淘宝搜索](https://s.taobao.com/search?q=2x15P%20%E8%B4%B4%E7%89%87%E6%8E%92%E6%AF%8D%202.54mm%20%E5%8F%8C%E6%8E%92) |
| （待补实物图<br>按规格核对） | SW1 | C&K OS102011MA1QN1 SPDT 侧拨拨动开关，信号脚 P2mm/孔径0.9mm，固定脚 x=−2.1/6.1mm 孔径1.5mm。不是 OS102011**MS2**QN1<br>国产品牌（如星坤/XKB）同尺寸型号可替代，注意脚距 | 1 | — | [淘宝搜索](https://s.taobao.com/search?q=OS102011MA1QN1) |

⚠️ **J1/J2 的配合高度尚未锁定**（本仓库三个已知遗留问题之一）：插针-排母-机身三者叠高需用 3D 打印件试装确认后再下单，详见 [BOM.md 采购规格列](../pcb/m5-pantilt-v1.0/manufacture/jlcpcb/BOM.md)。

## 2. 插件连接器（自购自焊，共 6 件）
| 图片 | 位号 | 元件描述 | 单板数量 | 参考单价 | 购买链接 |
|---|---|---|---:|---|---|
| ![](../images/components/C160259_front.jpg) | J3, J8 | JST EH B3B-EH-A 2.5mm 3P 直插（舵机 PWM 口，仅 SG90 路线用）<br>JST B3B-EH-A(LF)(SN)<br>⚠️ 串行舵机路线不焊 J3/J8 | 2 | ¥0.015 | [LCSC C160259](https://www.lcsc.com/product-detail/wire-to-board-connector_jst-b3b-eh-a-lf-sn_C160259.html)<br>[淘宝搜索](https://s.taobao.com/search?q=B3B-EH-A%20JST%20EH%202.5mm) |
| ![](../images/components/C2319_front.jpg) | J5 | PH2.0 2P 直插电池口（BOOMELE PH-2A，兼容 JST PH）<br>BOOMELE PH-2A | 1 | ¥0.002 | [LCSC C2319](https://www.lcsc.com/product-detail/wire-to-board-connector_boomele-boom-precision-elec-ph-2a_C2319.html)<br>[淘宝搜索](https://s.taobao.com/search?q=PH2.0%202P%20%E7%9B%B4%E6%8F%92) |
| ![](../images/components/C157926_front.jpg) | J6 | JST PH S4B-PH-K-S 2.0mm 4P 侧插（扩展口）<br>JST S4B-PH-K-S(LF)(SN)<br>⚠️ 注意是弯脚侧插，不是直插 | 1 | ¥0.021 | [LCSC C157926](https://www.lcsc.com/product-detail/wire-to-board-connector_jst-s4b-ph-k-s-lf-sn_C157926.html)<br>[淘宝搜索](https://s.taobao.com/search?q=S4B-PH-K-S%20%E4%BE%A7%E6%8F%92) |
| ![](../images/components/C20079_front.jpg) | J7 | XH2.5 2P 直插外部 5V 电源口（BOOMELE XH-2A）<br>BOOMELE XH-2A | 1 | ¥0.002 | [LCSC C20079](https://www.lcsc.com/product-detail/wire-to-board-connector_boomele-boom-precision-elec-xh-2a_C20079.html)<br>[淘宝搜索](https://s.taobao.com/search?q=XH2.5%202P%20%E7%9B%B4%E6%8F%92) |

> 若选插件全包（双面 SMT+插件），用 `m5-pantilt-bom-full-assembly.csv` + `m5-pantilt-cpl-full-assembly.csv` 报价，上表即可跳过；连接器仍在嘉力创现货库，价格极低。

## 3. 为什么贴片料不用自己买

默认 SMT 订单使用 `m5-pantilt-bom-jlc.csv`（19 组、26 件），全部为嘉力创深圳仓现货（核对于 2026-10-20），由嘉力创采购并贴装，费用在下单时一并结算。参考单价（1 件阶梯价）合计约 ¥0.8——但 SMT 有最小计费（经济型约 ¥70 起/2 块板），实际以订单报价为准。

## 4. 板外配件（不在 PCB BOM 内）

| 配件 | 规格 | 数量 | 购买链接 |
|---|---|---:|---|
| M5Stack 主控 | CoreS3 / Core2 / Core Basic / Core Gray 任一（M-BUS 2×15） | 1 | [淘宝搜索 M5Stack CoreS3](https://s.taobao.com/search?q=M5Stack%20CoreS3)（认准 M5Stack 官方店铺） |
| 舵机（PWM 路线） | SG90 / MG90S，或 XL330（需串行/总线转接） | 2 | 见 [v0-sg90 路线](../v0-sg90-route/README.md) / [v1-xl330 路线](../v1-xl330-route/README.md) |
| 螺丝铜柱 | M2/M3 组合（配合板上 4 组机械孔） | 1 套 | [淘宝搜索 M2 M3 铜柱 螺丝包](https://s.taobao.com/search?q=M2%20M3%20铜柱%20螺丝%20套装) |
| 电池（可选） | PH2.0 插头锂电池（J5 口） | 1 | [淘宝搜索 PH2.0 插头 锂电池](https://s.taobao.com/search?q=PH2.0%20插头%203.7V%20锂电池) |

机身 3D 打印件见 [stl](../stl)；整机路线选择见[主页](../README.md)。

## 5. 成本速算（单次 2 块板，2026-10 参考价）

- PCB 打样（2 层 10×10cm 以内）：约 ¥30–60
- SMT 经济装配（含钢网、贴装、26 件贴片料）：约 ¥70–120
- 寄料件 J1/J2/SW1：约 ¥5–15（多买备用）
- 插件连接器 6 件：约 ¥3–8
- **小计（不含主控/舵机/机身）：约 ¥110–200**

总预算与整机路线对比见 [主页预算章节](../README.md)。
