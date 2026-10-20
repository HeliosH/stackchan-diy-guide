# 自己焊接方案：全部采购元器件清单

不依赖 SMT 代工，所有元器件自己采购、自己焊接。适合想练习手焊、或想一次多备几套料的情况。难度提示：本板以 0603 阻容 + SOT-23 + SOP-8 为主，**建议热风枪或恒温烙铁 + 镊子 + 放大镜**；U1（SOP-8）和 0603 元件对手焊新手有一定难度，但都在可练习范围。

> 图片来自 LCSC 产品页，存放于本仓库 `images/components/`。淘宝给出的是精确关键词搜索链接（商品链接会失效）；同一规格可任选销量高、评价好的店铺，电阻电容尽量一次在同店凑单（满包邮）。

## 1. 贴片元器件（SMD）
| 图片 | 位号 | 元件描述 | 单板数量 | 参考单价 | 购买链接 |
|---|---|---|---:|---|---|
| ![](../images/components/C15008_front.jpg) | C1–C4 | 100µF 6.3V X5R 1206 贴片钽/陶瓷电容（三星 CL31A107MQHNNNE）<br>Samsung Electro-Mechanics CL31A107MQHNNNE | 4 | ¥0.105 | [LCSC C15008](https://www.lcsc.com/product-detail/multilayer-ceramic-capacitors-mlcc-smd-smt_samsung-electro-mechanics-cl31a107mqhnnne_C15008.html)<br>[淘宝搜索](https://s.taobao.com/search?q=1206%20100UF%206.3V%20%E8%B4%B4%E7%89%87%E7%94%B5%E5%AE%B9) |
| ![](../images/components/C14663_front.jpg) | C5 | 100nF 50V X7R 0603 贴片电容（YAGEO CC0603KRX7R9BB104）<br>YAGEO CC0603KRX7R9BB104 | 1 | ¥0.026 | [LCSC C14663](https://www.lcsc.com/product-detail/multilayer-ceramic-capacitors-mlcc-smd-smt_yageo-cc0603krx7r9bb104_C14663.html)<br>[淘宝搜索](https://s.taobao.com/search?q=0603%20104%20100nF%20%E8%B4%B4%E7%89%87%E7%94%B5%E5%AE%B9) |
| （暂无图片） | D1 | SS54 肖特基二极管 40V/5A SMA（电源反接保护/舵机总线）<br>Doeshare SS54<br>⚠️ 无图片：该料号在 LCSC 图床已下架，SS54 为极常见料，按型号购买即可 | 1 | ¥0.036 | [LCSC C2931790](https://www.lcsc.com/product-detail/schottky-diodes_doeshare-ss54_C2931790.html)<br>[淘宝搜索](https://s.taobao.com/search?q=SS54%20SMA%20%E8%82%96%E7%89%B9%E5%9F%BA%E4%BA%8C%E6%9E%81%E7%AE%A1) |
| ![](../images/components/C255587_front.jpg) | D2 | PMEG3030EP 30V/3A 低压降肖特基 SOD-128（Nexperia）<br>Nexperia PMEG3030EP,115 | 1 | ¥0.341 | [LCSC C255587](https://www.lcsc.com/product-detail/schottky-diodes_nexperia-pmeg3030ep-115_C255587.html)<br>[淘宝搜索](https://s.taobao.com/search?q=PMEG3030EP) |
| ![](../images/components/C2886430_front.jpg) | Q1 | IRLML6402 P 沟道 MOSFET −20V/−3.7A SOT-23（USB 供电路径切换）<br>Guangdong Hottech IRLML6402 | 1 | ¥0.046 | [LCSC C2886430](https://www.lcsc.com/product-detail/mosfets_guangdong-hottech-irlml6402_C2886430.html)<br>[淘宝搜索](https://s.taobao.com/search?q=IRLML6402) |
| ![](../images/components/C2139_front.jpg) | Q2 | BC857 PNP 三极管 45V/100mA SOT-23<br>Jiangsu Changjing Electronics Technology Co., Ltd. BC857(RANGE:420-800) | 1 | ¥0.031 | [LCSC C2139](https://www.lcsc.com/product-detail/bipolar-bjt_jiangsu-changjing-electronics-technology-co-ltd-bc857-range-420-800_C2139.html)<br>[淘宝搜索](https://s.taobao.com/search?q=BC857%20SOT-23) |
| ![](../images/components/C25804_front.jpg) | R1 | 10kΩ ±1% 0603 厚膜电阻<br>UNI-ROYAL 0603WAF1002T5E | 1 | ¥0.018 | [LCSC C25804](https://www.lcsc.com/product-detail/chip-resistor-surface-mount_uni-royal-uniroyal-elec-0603waf1002t5e_C25804.html)<br>[淘宝搜索](https://s.taobao.com/search?q=0603%2010K%201%25%20%E8%B4%B4%E7%89%87%E7%94%B5%E9%98%BB) |
| ![](../images/components/C23186_front.jpg) | R2 | 5.1kΩ ±1% 0603（USB CC 识别）<br>UNI-ROYAL 0603WAF5101T5E | 1 | ¥0.006 | [LCSC C23186](https://www.lcsc.com/product-detail/chip-resistor-surface-mount_uni-royal-uniroyal-elec-0603waf5101t5e_C23186.html)<br>[淘宝搜索](https://s.taobao.com/search?q=0603%205.1K%201%25%20%E8%B4%B4%E7%89%87%E7%94%B5%E9%98%BB) |
| ![](../images/components/C21190_front.jpg) | R3, R4 | 1kΩ ±1% 0603（LED/隔离）<br>UNI-ROYAL 0603WAF1001T5E | 2 | ¥0.010 | [LCSC C21190](https://www.lcsc.com/product-detail/chip-resistor-surface-mount_uni-royal-uniroyal-elec-0603waf1001t5e_C21190.html)<br>[淘宝搜索](https://s.taobao.com/search?q=0603%201K%201%25%20%E8%B4%B4%E7%89%87%E7%94%B5%E9%98%BB) |
| ![](../images/components/C25819_front.jpg) | R5 | 47kΩ ±1% 0603（Q1 栅极上拉）<br>UNI-ROYAL 0603WAF4702T5E | 1 | ¥0.012 | [LCSC C25819](https://www.lcsc.com/product-detail/chip-resistor-surface-mount_uni-royal-uniroyal-elec-0603waf4702t5e_C25819.html)<br>[淘宝搜索](https://s.taobao.com/search?q=0603%2047K%201%25%20%E8%B4%B4%E7%89%87%E7%94%B5%E9%98%BB) |
| ![](../images/components/C22975_front.jpg) | R6 | 2kΩ ±1% 0603<br>UNI-ROYAL 0603WAF2001T5E | 1 | ¥0.008 | [LCSC C22975](https://www.lcsc.com/product-detail/chip-resistor-surface-mount_uni-royal-uniroyal-elec-0603waf2001t5e_C22975.html)<br>[淘宝搜索](https://s.taobao.com/search?q=0603%202K%201%25%20%E8%B4%B4%E7%89%87%E7%94%B5%E9%98%BB) |
| ![](../images/components/C4184_front.jpg) | R7 | 20kΩ ±1% 0603<br>UNI-ROYAL 0603WAF2002T5E | 1 | ¥0.008 | [LCSC C4184](https://www.lcsc.com/product-detail/chip-resistor-surface-mount_uni-royal-uniroyal-elec-0603waf2002t5e_C4184.html)<br>[淘宝搜索](https://s.taobao.com/search?q=0603%2020K%201%25%20%E8%B4%B4%E7%89%87%E7%94%B5%E9%98%BB) |
| ![](../images/components/C4190_front.jpg) | R8, R15 | 2.2kΩ ±1% 0603（RS485 端接/偏置）<br>UNI-ROYAL 0603WAF2201T5E | 2 | ¥0.006 | [LCSC C4190](https://www.lcsc.com/product-detail/chip-resistor-surface-mount_uni-royal-uniroyal-elec-0603waf2201t5e_C4190.html)<br>[淘宝搜索](https://s.taobao.com/search?q=0603%202.2K%201%25%20%E8%B4%B4%E7%89%87%E7%94%B5%E9%98%BB) |
| ![](../images/components/C21189_front.jpg) | R13, R14 | 0Ω ±1% 0603（预留跳线，默认不装）<br>UNI-ROYAL 0603WAF0000T5E<br>⚠️ 本方案默认不焊接，备 2 个即可 | 2 | ¥0.008 | [LCSC C21189](https://www.lcsc.com/product-detail/chip-resistor-surface-mount_uni-royal-uniroyal-elec-0603waf0000t5e_C21189.html)<br>[淘宝搜索](https://s.taobao.com/search?q=0603%200%CE%A9%20%E8%B4%B4%E7%89%87%E7%94%B5%E9%98%BB) |
| ![](../images/components/C668204_front.jpg) | U1 | MAX3485ESA 3.3V RS485 收发器 SOP-8（舵机总线）<br>UMW MAX3485ESA(UMW) | 1 | ¥0.060 | [LCSC C668204](https://www.lcsc.com/product-detail/rs-485-rs-422-ics_umw-youtai-semiconductor-co-ltd-max3485esa_C668204.html)<br>[淘宝搜索](https://s.taobao.com/search?q=MAX3485%20SOP-8) |

## 2. 插件连接器（THT）
| 图片 | 位号 | 元件描述 | 单板数量 | 参考单价 | 购买链接 |
|---|---|---|---:|---|---|
| ![](../images/components/C160259_front.jpg) | J3, J8 | JST EH B3B-EH-A 2.5mm 3P 直插（舵机 PWM 口，仅 SG90 路线用）<br>JST B3B-EH-A(LF)(SN)<br>⚠️ 串行舵机路线不焊 J3/J8 | 2 | ¥0.015 | [LCSC C160259](https://www.lcsc.com/product-detail/wire-to-board-connector_jst-b3b-eh-a-lf-sn_C160259.html)<br>[淘宝搜索](https://s.taobao.com/search?q=B3B-EH-A%20JST%20EH%202.5mm) |
| ![](../images/components/C2319_front.jpg) | J5 | PH2.0 2P 直插电池口（BOOMELE PH-2A，兼容 JST PH）<br>BOOMELE PH-2A | 1 | ¥0.002 | [LCSC C2319](https://www.lcsc.com/product-detail/wire-to-board-connector_boomele-boom-precision-elec-ph-2a_C2319.html)<br>[淘宝搜索](https://s.taobao.com/search?q=PH2.0%202P%20%E7%9B%B4%E6%8F%92) |
| ![](../images/components/C157926_front.jpg) | J6 | JST PH S4B-PH-K-S 2.0mm 4P 侧插（扩展口）<br>JST S4B-PH-K-S(LF)(SN)<br>⚠️ 注意是弯脚侧插，不是直插 | 1 | ¥0.021 | [LCSC C157926](https://www.lcsc.com/product-detail/wire-to-board-connector_jst-s4b-ph-k-s-lf-sn_C157926.html)<br>[淘宝搜索](https://s.taobao.com/search?q=S4B-PH-K-S%20%E4%BE%A7%E6%8F%92) |
| ![](../images/components/C20079_front.jpg) | J7 | XH2.5 2P 直插外部 5V 电源口（BOOMELE XH-2A）<br>BOOMELE XH-2A | 1 | ¥0.002 | [LCSC C20079](https://www.lcsc.com/product-detail/wire-to-board-connector_boomele-boom-precision-elec-xh-2a_C20079.html)<br>[淘宝搜索](https://s.taobao.com/search?q=XH2.5%202P%20%E7%9B%B4%E6%8F%92) |

## 3. M-BUS 连接器与开关（无现货料号，按规格购买）
| 图片 | 位号 | 采购规格 | 单板数量 | — | 购买链接 |
|---|---|---|---:|---|---|
| （待补实物图<br>按规格核对） | J1 | 2×15 P2.54mm **贴片（SMD）双排排针**，垂直安装于底面（Bottom），焊盘中心 x=±2.525mm、焊盘 3.15×1mm，触点行距 2.54mm。插针高度需匹配 M-BUS 叠高（尚未最终确认，下单前用 3D 打印机身试装核对）<br>⚠️ 单排 THT 排针不可用（曾出现替代料 C2337 错选为单排直插） | 1 | — | [淘宝搜索](https://s.taobao.com/search?q=2x15P%20%E8%B4%B4%E7%89%87%E6%8E%92%E9%92%88%202.54mm%20%E5%8F%8C%E6%8E%92) |
| （待补实物图<br>按规格核对） | J2 | 2×15 P2.54mm **贴片（SMD）双排排母**，垂直安装于顶面（Top），焊盘中心 x=±2.52mm、焊盘 3×1mm。排母高度需与 J1 插针配合并匹配机身叠高<br>（M5Stack Core 与底板对插的核心连接器） | 1 | — | [淘宝搜索](https://s.taobao.com/search?q=2x15P%20%E8%B4%B4%E7%89%87%E6%8E%92%E6%AF%8D%202.54mm%20%E5%8F%8C%E6%8E%92) |
| （待补实物图<br>按规格核对） | SW1 | C&K OS102011MA1QN1 SPDT 侧拨拨动开关，信号脚 P2mm/孔径0.9mm，固定脚 x=−2.1/6.1mm 孔径1.5mm。不是 OS102011**MS2**QN1<br>国产品牌（如星坤/XKB）同尺寸型号可替代，注意脚距 | 1 | — | [淘宝搜索](https://s.taobao.com/search?q=OS102011MA1QN1) |

## 4. 采购数量建议

| 类别 | 建议购买量 | 说明 |
|---|---|---|
| 0603 电阻/电容 | 每规格 ≥20 个 | 淘宝通常 100 个/包（约 ¥1–3），丢失率考虑多备 |
| SOT-23 / SOP-8 / 二极管 | 每规格 3–5 个 | 按个卖或 10 个/包，留烧毁备用 |
| 连接器 J1/J2/SW1 | 各 2–3 个 | 寄料/试装损耗 |
| THT 连接器 | 每规格 2–5 个 | 极便宜，多备无妨 |

**全套餐成本估算（不含主控/舵机/PCB 打样）：约 ¥15–30**（主要被 U1、D2、Q1 撑起，其余都是分币级）。

## 5. 焊接耗材与工具（如已有可跳过）

| 物品 | 用途 | 购买链接 |
|---|---|---|
| 恒温烙铁（如 T12）+ 烙铁头 | 主力工具 | [淘宝搜索 T12 恒温烙铁](https://s.taobao.com/search?q=T12%20恒温烙铁%20套装) |
| 焊锡丝 0.5–0.8mm（有铅更好焊） | 焊接 | [淘宝搜索 焊锡丝 0.6mm](https://s.taobao.com/search?q=焊锡丝%200.6mm%206337) |
| 助焊剂/松香膏 | 0603 与 SOP-8 必备 | [淘宝搜索 助焊膏 松香](https://s.taobao.com/search?q=助焊膏%20贴片焊接) |
| 防静电镊子 | 夹取 0603 | [淘宝搜索 防静电镊子 弯头](https://s.taobao.com/search?q=防静电镊子%20弯头%20贴片) |
| 放大镜/台灯 | 检查焊点 | [淘宝搜索 台式放大镜 带灯](https://s.taobao.com/search?q=台式放大镜%20带灯%20维修) |
| 吸锡带 | 返修 | [淘宝搜索 吸锡带](https://s.taobao.com/search?q=吸锡带%20编带) |
| 万用表 | 通断/电压检查 | [淘宝搜索 万用表 数字](https://s.taobao.com/search?q=数字万用表%20家用) |

## 6. 焊接顺序建议

1. 先焊最矮最小的（0603 电阻电容 → SOT-23 → SMA/SOD-128 二极管 → SOP-8 U1）；
2. 再焊 J1/J2 贴片连接器（对位后先焊一个角，确认垂直再焊其余）；
3. 最后焊 THT 连接器和 SW1（先插装、翻面焊接）；
4. 焊完用万用表按 [ASSEMBLY.md 装配检查清单](../pcb/m5-pantilt-v1.0/manufacture/jlcpcb/ASSEMBLY.md) 逐项通断测试。

PCB 打样 Gerber 文件用 `pcb/m5-pantilt-v1.0/manufacture/jlcpcb/m5-pantilt-gerbers-jlcpcb.zip`（也可选任何打样厂）；注意若走纯打样（不贴片），下单时不需要 BOM/CPL。

焊接完成后的整机装配见 [k151-kit 路线](../k151-kit-route/README.md) 或 [主页](../README.md)。
