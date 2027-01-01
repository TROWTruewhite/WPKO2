# 模组（.wpkm）格式说明

模组文件是 UTF-8 编码的 JSON，扩展名 `.wpkm`，可在 CON 页「板子管理」中导入。导入后会按角色、板子与规则合并进本地数据，重复角色/板子会自动去重。

## 1. 顶层结构

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `magic` | string | 固定为 `"WPKM"` |
| `version` | string | 模组格式版本，当前为 `"1.0"` |
| `meta` | object | 模组信息：`id` / `name` / `author` / `description` / `created` / `requires` |
| `characters` | array | 角色定义列表 |
| `boards` | array | 板子定义列表 |
| `rules` | object（可选） | 模组级对局规则，作为板子默认规则 |

## 2. 角色定义（characters[]）

| 字段 | 说明 |
| --- | --- |
| `id` | 角色稳定标识，建议英文小写；缺省时按 name 派生 |
| `name` | 角色显示名 |
| `camp` | 阵营，如 `狼人阵营` / `好人阵营` |
| `desc` | 角色描述 |
| `tags` | 标签 id 列表（`attack` / `heal` / `night` / `day` / `open_eye` / `close_eye` / `info` / `protect` / `function` / `awaken`） |
| `abilities` | 显式技能列表；显式声明后 `[]` 表示确实没有技能，不再按 tags 推断 |
| `params` | 技能参数默认值：`{ "<ability>": { "<param>": value } }` |
| `meta` | 扩展信息（`version` / `author` 等；带 `explicit_abilities` 表示技能为显式声明） |

## 3. 板子定义（boards[]）

| 字段 | 说明 |
| --- | --- |
| `id` / `name` / `desc` / `stars` / `tags` | 板子基本信息，`stars` 为 0~5 |
| `roles` | `[{"role": {角色快照}, "count": 数量}]`，数量之和即玩家人数 |
| `rules` | 板子级规则（见下节），覆盖模组级/默认规则 |
| `role_overrides` | 板子内对某些角色特性的覆盖：`{ "<角色 id 或名称>": { "<ability>": { "<param>": value } } }` |

## 4. 规则（rules）

```json
{
  "win": { "mode": "parity" },
  "guard_heal_conflict": false,
  "vote": {
    "allow_self_vote": false,
    "allow_abstain": true,
    "tie_mode": "no_exile"
  }
}
```

| 字段 | 可选值 / 说明 |
| --- | --- |
| `win.mode` | `parity`（人数劣势判负，默认）/ `side`（屠边：神职或村民全灭）/ `all`（屠城：好人全灭） |
| `guard_heal_conflict` | `true` 表示同守同救死亡，`false` 表示不死 |
| `sheriff` | 警长规则：`true` 或 `{"enabled": true, "vote_weight": 1.5}`；启用后首日先进行警长竞选，平票进入 PK 台（仅未上 PK 的玩家投票），仍平票则本局无警长；警长放逐投票按权重计票 |
| `vote.allow_self_vote` | 是否允许投自己 |
| `vote.allow_abstain` | 是否允许弃票 |
| `vote.tie_mode` | `no_exile`（平票无人出局）/ `random`（平票者随机出局）/ `revote`（平票者再投一轮） |

## 5. 可用技能与参数

参数默认值定义在 `core/schema.py` 的 `ABILITY_PARAM_DEFAULTS`，技能阶段与团队归属在 `core/abilities.py`。

| 技能 | 参数 |
| --- | --- |
| `wolf_kill` | `chat`(bool) 是否夜间交流；`self_kill`(bool) 是否允许自刀（狼人团队每晚固定只能开一刀，额外击杀需要不同技能的狼人） |
| `wolf_chat` | 无参数（狼人团队交流技能） |
| `seer_check` | `frequency`：`nightly` / `odd_night` / `even_night` |
| `witch_heal` | `uses`(int) 解药次数；`first_night_self_heal`(bool) 首夜是否可自救（第 2 夜起一律不可自救） |
| `witch_poison` | `uses`(int)；`can_self_poison`(bool)；`first_night`(bool)；`same_night_as_heal`(bool) |
| `guard_protect` | `can_guard_self`(bool)；`cannot_repeat_target`(bool)；`block_poison`(bool) |
| `hunter_shoot` | `on_night_death` / `on_vote_death` / `on_duel_death` / `on_hunter_death` / `poison_blocks` / `must_shoot`（均为 bool） |
| `idiot_flip` | `uses`(int) 翻牌次数；`lose_vote`(bool)；`immune_after_reveal`(bool) |
| `knight_duel` | `uses`(int)；`on_miss_dies`(bool) |

> 旧模组中的 `witch_heal.can_self_heal` 会在读取、校验与合并时自动映射为 `first_night_self_heal`。

## 6. 最小示例

```json
{
  "magic": "WPKM",
  "version": "1.0",
  "meta": {
    "id": "my_pack",
    "name": "示例模组",
    "author": "you",
    "description": "6 人示例局",
    "created": "2027-01-01",
    "requires": {"engine": ">=0.1"}
  },
  "rules": {
    "win": {"mode": "side"},
    "guard_heal_conflict": true
  },
  "characters": [
    {
      "id": "wolf",
      "name": "狼人",
      "camp": "狼人阵营",
      "desc": "每晚与同伴共同袭击一名玩家。",
      "tags": ["attack", "night", "open_eye"],
      "abilities": ["wolf_chat", "wolf_kill"],
      "params": {"wolf_kill": {"per_night": 1, "chat": true}},
      "meta": {"version": 1, "author": "you"}
    },
    {
      "id": "seer",
      "name": "预言家",
      "camp": "好人阵营",
      "desc": "每晚查验一名玩家。",
      "tags": ["info", "night", "open_eye"],
      "abilities": ["seer_check"],
      "params": {"seer_check": {"frequency": "nightly"}},
      "meta": {"version": 1, "author": "you"}
    },
    {
      "id": "witch",
      "name": "女巫",
      "camp": "好人阵营",
      "desc": "拥有一瓶解药和一瓶毒药。",
      "tags": ["heal", "attack", "night", "open_eye"],
      "abilities": ["witch_heal", "witch_poison"],
      "params": {
        "witch_heal": {"uses": 1, "first_night_self_heal": true},
        "witch_poison": {"uses": 1, "same_night_as_heal": false}
      },
      "meta": {"version": 1, "author": "you"}
    },
    {
      "id": "villager",
      "name": "村民",
      "camp": "好人阵营",
      "desc": "没有特殊能力的普通村民。",
      "tags": ["close_eye", "day"],
      "abilities": [],
      "params": {},
      "meta": {"version": 1, "author": "you"}
    }
  ],
  "boards": [
    {
      "id": "demo_6",
      "name": "示例 6 人局",
      "desc": "2 狼人、预言家、女巫、2 村民。",
      "stars": 2,
      "tags": [],
      "roles": [
        {
          "role": {
            "id": "wolf", "name": "狼人", "camp": "狼人阵营",
            "desc": "每晚与同伴共同袭击一名玩家。",
            "tags": ["attack", "night", "open_eye"],
            "abilities": ["wolf_chat", "wolf_kill"],
            "params": {"wolf_kill": {"per_night": 1, "chat": true}}
          },
          "count": 2
        },
        {
          "role": {
            "id": "seer", "name": "预言家", "camp": "好人阵营",
            "desc": "每晚查验一名玩家。",
            "tags": ["info", "night", "open_eye"],
            "abilities": ["seer_check"],
            "params": {"seer_check": {"frequency": "nightly"}}
          },
          "count": 1
        },
        {
          "role": {
            "id": "witch", "name": "女巫", "camp": "好人阵营",
            "desc": "拥有一瓶解药和一瓶毒药。",
            "tags": ["heal", "attack", "night", "open_eye"],
            "abilities": ["witch_heal", "witch_poison"],
            "params": {
              "witch_heal": {"uses": 1, "first_night_self_heal": true},
              "witch_poison": {"uses": 1, "same_night_as_heal": false}
            }
          },
          "count": 1
        },
        {
          "role": {
            "id": "villager", "name": "村民", "camp": "好人阵营",
            "desc": "没有特殊能力的普通村民。",
            "tags": ["close_eye", "day"],
            "abilities": [],
            "params": {}
          },
          "count": 2
        }
      ],
      "rules": {"win": {"mode": "parity"}},
      "role_overrides": {
        "女巫": {"witch_heal": {"first_night_self_heal": false}}
      }
    }
  ]
}
```

## 7. 校验

模组导入前会经过 `core/mod_format.py` 的 `validate_mod()` 校验：

- `magic` / `version` 正确，`characters`、`boards` 为数组；
- 角色 `id` 不重复，`name` 必填，`abilities` 必须是核心已注册技能；
- 板子角色数量大于 0，角色引用的技能必须已注册；
- `rules`、`role_overrides` 的字段名和取值必须在允许范围内。

也可以把该示例保存为 `demo.wpkm` 后在 CON 页导入体验。
