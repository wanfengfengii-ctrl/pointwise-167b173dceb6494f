# 榆桥社区展馆团组导览

带队老师选择固定教案修订，为团次成员编排具名触读和口述项目。站务员领取工作单、办理讲解并保存原执。老师可以转交原单中的部分项目，按进度处理待核和缺项，最后按原领取号查看固定结程。

## 运行

使用 Python 3.11 标准库。正常回归从项目根目录执行 `python3 -B check_project.py`。日样例可单独执行 `python3 -B -m unittest tests.test_day.DayTests.test_teaching_day`。样例通过本机 HTTP 运行，使用独立临时库，输出补讲前缺项和最终结程。`examples/day.json` 提供本次编排、办理号和转站目标。

手动运行可在各终端使用以下命令。服务绑定本机回环地址，协调端站点路由来自 `run.json`。

```text
python3 -B -m station.service --station east --db data/east.sqlite --port 8011
python3 -B -m station.service --station west --db data/west.sqlite --port 8012
python3 -B -m station.service --station hall --db data/hall.sqlite --port 8013
python3 -B -m visit.service --db data/coordinator.sqlite --seed examples/teaching.json --config run.json
```

首次启动创建库和样例教案。重启沿用原库、已登记的修订、工作单和历史。用其他站点名打开既有站库会报身份冲突。样例里的 `hall` 对 R1 只支持口述，可用于验证触读分站的拒绝行为。

## 协调端 JSON API

以下路径接受 HTTP POST，正文是 JSON 对象。以 `http://127.0.0.1:8010` 为协调端地址。项目键 `touch` 代表触读，`oral` 代表口述。

| 路径 | 请求 | 成功结果 |
| --- | --- | --- |
| `/edition` | `edition` | 修订的项目、形式及站点能力。选入团次的项目全为必做。 |
| `/register_edition` | 与 `examples/teaching.json` 相同的结构 | 固定一个完整新修订，返回 `created`。同修订号沿用原内容。 |
| `/assign` | `visit`、`edition`、有序 `placements`，每项含 `member`、`project`、`station` | 按站返回 `orders`，每张单有 `visit`、`order`、`station` 和具名 `items`。 |
| `/initial_order` | `visit`、`order` | 获取已发布的原工作单。 |
| `/load` | `visit`、`order`、`station` | 从协调库读取正式原单并交给指定站，返回本站仍可首次办理的具名 `items`。 |
| `/progress` | `visit` | 原编排顺序的具名进度。`assigned` 等待收单，`ready` 可办，`done` 附实际站点和原执号，`pending` 表示转站待核，`unknown` 表示当前办站状态无法读取。 |
| `/move` | `visit`、`number`、`origin_order`、`destination`、`targets` | 返回逐项 `outcomes`，以及已获证的接办引用 `ready`。 |
| `/move_status` | `visit`、`number` | 按原申请核回待核项目，返回相同结构。 |
| `/close_visit` | `visit`、`number` | `incomplete` 附具名 `missing`，或 `issued` 附固定 `record`。 |
| `/read_visit` | `number` | 读取已签成的固定档案。 |
| `/merge_members` | `visit`、`number`、`primary`、`duplicate`、`keeper` | 合并同团同一人的两条报名；待核返回 202 `{"state":"pending"}`，成功返回 `state:"merged"` 与五个请求字段。契约见 `MERGE_MEMBERS.md`。 |

`targets` 和工作单的 `items` 采用 `[成员, 项目]` 对。目标顺序变化及重复目标按同一集合比较。每项至多登记一笔转站，接办单包含该次核准的一项，接力转站超出本版范围。转站结果 `retained` 附旧站原执，`received` 附接站单号，`pending` 等下一次按号核回。接站登记的回应丢失时，协调端先显示待核，原号查回持久登记后发出接办引用。已确认的其他项可以继续办理。

同团同一人的两条报名可用 `POST /merge_members` 合并：每个未封册团次限一次，两条报名恰有一个共同项目且其原单分处两站，`keeper` 取两站之一。协调端查实两站首办情况后把合并事实登记到相关站；合并成功后共同项目在指定站凭任一旧纸单合计只办一次，原执照记实际站点与所用纸单，待核或成功后共同项目的新转站一律 409。待核时合并重投与 `/close_visit` 均返回 202 且不出档，独有项目照常办理。合并档案以主报名承接项目并集，`items` 元素用 `credited` 与 `other_receipts` 保留全部真实原执；完整规则与样例见 `MERGE_MEMBERS.md`。

## 站端 JSON API

站务员向具体站地址提交 `/deliver`，正文含 `station`、`visit`、`order`、`member`、`project`、`number`。例如东站已收单后可提交 `{"station":"east","visit":"T01","order":"W01","member":"甲","project":"touch","number":"E01"}`。西站使用转站返回的接办单号。在本站办理号同参时返回原执，异参拒绝，新号需要首次办理资格。实做以站内首次实绩提交为准。

站端 `/executables` 可按 `visit` 查询具名可办项，可加 `order` 过滤。`/receipts` 按 `visit` 查询本站实际原执。站端的全单 `/load` 和交割、接办登记及其查回路径供协调服务调用；合并事实经 `/register_merge` 登记到共同项目的两站，使指定站在与协调端断联时仍能凭任一旧纸单办理唯一一次共同首办。运行配置面向可信本地服务及站务员，协调服务负责从正式原单和已核交割事实派单。

不适配、错站及超出原单的转站目标为 422，资格或办理号冲突为 409，未知对象为 404，输入格式错误为 400。站点通讯或存储故障可使结果未知，原号可用于重试。结程遇到不可读取的实绩来源时返回运行故障，缺项表示成功读取实绩后仍有必做项未覆盖。重复读取同一原执只计一次，同一具名项目的冲突原执阻止签成。结程明细按原编排顺序固定，同一团次再次结程返回原领取号。
