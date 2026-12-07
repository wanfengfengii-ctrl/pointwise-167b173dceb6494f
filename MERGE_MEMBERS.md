# 同团重复报名合并

带队老师确认两条报名属于同一人后，可以在当前团次合并。默认教案用 `touch` 表示触读，`oral` 表示口述。原派单、收单、办理和普通结程接口见 `README.md`。

## 受理合并

协调端 `POST /merge_members` 接受五个非空字符串。`visit` 是团次，`number` 是该团次的合并号，`primary` 和 `duplicate` 是两条原报名，`keeper` 是共同项目的指定受理站。

每个未封册团次限一次合并。两条不同的报名恰有一个共同项目，该项目的两张原单已在不同站装载，指定站取其中之一。任一报名的共同项目已有转站登记时，拒绝合并。合并待核或成功后，拒绝登记涉及该共同项目的新转站。独有项目仍按原单和原规则办理。

无法确认结果时返回 HTTP 202 和 `{"state":"pending"}`。成功返回 HTTP 200，正文含 `state`（值为 `merged`）和请求中的五个字段。待核可按原号原参重投。成功后同号同参重投仍返回同一结果，重开或封册后也可以领取。改参、另号争办、资格不符或封册后发起新合并返回 HTTP 409。未知团次或报名返回 HTTP 404，字段无效返回 HTTP 400。

## 凭旧纸单办理

合并成功前须核明两站的首办情况。有已经成立的共同项目原执时，两张旧纸单均不能再产生新首执。若均无实绩，在指定站用其中任一张旧纸单都可以首办，两张纸合计只能办一次。指定站与协调端断联后仍可受理。

站端 `POST /deliver` 的请求字段沿用原接口。`station` 填实际受理站，`order` 和 `member` 填所持的原纸单。成功原执沿用 V1 字段，`station` 记实际受理站，`order` 和 `member` 记所用纸单。没有首办资格的新号返回 HTTP 409。已成原执始终可以在原受理站按原号原参领取，改参返回 HTTP 409。合并待核期间，共同项目可以暂缓，独有项目照办。

## 结程与领档

合并待核时，`POST /close_visit` 返回 HTTP 202，不生成档案。合并成功后，已有的 `incomplete` 和 `issued` 两种结程结果沿用。主报名承接两个报名的必做项目并集。同一个共同项目只占一行，其他成员按原报名计。结清和缺项均按合并后的成员项目在原编排中首次出现的位置排列。`incomplete` 的 `missing` 仍使用 `member` 和 `project`，合并报名的缺项列在主报名下。

签出的合并档案沿用 `visit`、`number`、`edition`、`required` 和 `items`。`required` 是按结程顺序列出的 `[member, project]` 数组。每个 `items` 元素含合并后的 `member`、`project`、计入的完整 V1 原执 `credited`、其余真实原执数组 `other_receipts`。没有其余原执时数组为空。共同项目只有一份原执时采用该份，若合并前两条报名各有一份，则计入主报名原执并保留另一份。原执中的 `member`、`station` 和 `order` 保留当时的原报名、实际站点与纸单。`/read_visit` 凭领取号返回原 `record`，重开后保持相同内容。普通团次和已有档案沿用 V1 结构。

## 团次样例

`POST /assign` 使用下列编排，再分别向西站和东站装载 `W01`、`W02`。

```json
{"visit":"T01","edition":"R1","placements":[{"member":"甲-重登","project":"touch","station":"west"},{"member":"甲-重登","project":"oral","station":"east"},{"member":"甲","project":"touch","station":"east"}]}
```

老师向 `POST /merge_members` 提交合并请求。

```json
{"visit":"T01","number":"M01","primary":"甲","duplicate":"甲-重登","keeper":"east"}
```

若西站已用 `W01` 把触读办成 `X01`，即使该次回包丢失，合并成功后东站的 `W02` 也不能再办触读。`X01` 仍可在西站复领，结程此时只缺甲的口述。东站按 `W02` 为「甲-重登」办理口述后，档案依次结清甲的触读、口述，原执中的报名与纸单照实保留。

若合并前两站均未做触读，成功后站务员可向东站提交西站旧纸单。若此纸先办成，返回的原执记 `east`、`W01` 和「甲-重登」，此后东站原纸也不能再办触读。东站原纸先办的情形同样只产生一次实做。

```json
{"station":"east","visit":"T01","order":"W01","member":"甲-重登","project":"touch","number":"E02"}
```

`python3 -B -m unittest merge_scenario.V1` 演练普通团次。`python3 -B -m unittest merge_scenario.Merge` 核验合并功能，失败时返回非零退出码。