<!-- Production metadata omitted from this public example. -->

# doc-summary · Agent 技能脚手架

一个可直接用于 GitHub 发布的 **Agent 技能（Skill）** 项目模板。技能主题为「文档摘要生成」：给定本地文档，产出一句话概述、分级要点、关键数据表与待确认事项。

本仓库既是可直接使用的技能，也是你自己写新技能时的起点——把 `SKILL.md` 里的能力描述替换成你的，把 `scripts/` 与 `references/` 换成你的资源即可。

> 发布提示：当前脚手架目录名为 `skill-github-starter`，而 `SKILL.md` 中的技能名是 `doc-summary`。正式发布前建议把目录重命名为 `doc-summary`，与 frontmatter 的 `name` 保持一致，避免加载器按目录名扫描时对不上。

## 目录结构

```
skill-github-starter/
├── SKILL.md                        # 技能主文件：YAML frontmatter + 执行步骤
├── README.md                       # 本文件
├── .gitignore                      # 忽略系统与编辑器临时文件
├── scripts/
│   └── summarize.py                # 摘要预处理脚本（仅依赖标准库）
└── references/
    └── summary-writing-guide.md    # 摘要写作规范参考文档
```

## 什么是「Agent 技能」

技能是一份会被 Agent 按需加载的说明书：`SKILL.md` 的 YAML frontmatter 声明 **名字** 与 **描述**，Agent 依据描述判断何时加载；正文则是加载后要遵循的执行步骤。`scripts/` 与 `references/` 放被步骤引用的可执行脚本和参考文档，让步骤可以落到真实操作上，而不是只靠语言描述。

## 安装

### 方式一：作为独立仓库克隆

```bash
git clone https://github.com/<your-account>/doc-summary.git
```

把整个目录放入你的 Agent 技能目录（不同平台路径不同，常见位置如下）：

- Claude 系客户端：`~/.claude/skills/doc-summary/`
- 自建 Agent 框架：放入约定的 `skills/` 目录，确保加载器能扫描到 `SKILL.md`

目录名建议与 frontmatter 中的 `name` 保持一致。

### 方式二：作为模板复制

```bash
cp -r skill-github-starter my-new-skill
```

然后修改 `SKILL.md` 的 `name`、`description` 与正文步骤，替换 `scripts/`、`references/` 中的示例资源。

## 使用

技能被加载后，Agent 会按 `SKILL.md` 的步骤执行。你也可以直接调用脚本做预处理：

```bash
# 基本用法：输出 Markdown 预处理结果
python scripts/summarize.py --input temp/报告.txt

# 指定代表句数量
python scripts/summarize.py --input temp/报告.txt --max-sentences 10

# 输出 JSON，便于下游程序消费
python scripts/summarize.py --input temp/报告.txt --format json

# 写入文件
python scripts/summarize.py --input temp/报告.txt --output output/preprocess.md
```

参数说明：

| 参数 | 必填 | 默认值 | 说明 |
|---|---|---|---|
| `--input` | 是 | — | 输入纯文本文件路径（`.txt` / `.md`），需为解析后的正文 |
| `--max-sentences` | 否 | `6` | 输出的代表句条数 |
| `--format` | 否 | `markdown` | 输出格式，可选 `markdown` / `json` |
| `--output` | 否 | 空 | 写入文件路径；留空则打印到标准输出 |

### 脚本做什么、不做什么

- **做**：编码兜底读取（UTF-8 → GB18030 → UTF-16）、页眉页脚与重复行清洗、中英文分句、双语关键词抽取、关键数值抽取、代表句打分排序。
- **不做**：不解析 PDF / DOCX 二进制结构，不做 OCR。这两步由调用方在进入脚本前完成。

运行环境：Python 3.9+，**无需安装任何第三方依赖**。

## 适配不同 Agent 平台

- frontmatter 只使用 `name` 与 `description` 两个字段，兼容主流实现的解析要求。
- `description` 中同时写了「**何时使用**」与「**何时不使用**」的触发特征，这是技能能否被正确加载的关键，改造模板时不要删掉这层语义。
- 步骤引用文件时使用相对路径（`scripts/...`），不写死绝对路径，保证跨机器可用。

## 发布到 GitHub

```bash
cd skill-github-starter
git init
git add .
git commit -m "feat: add doc-summary skill"
git branch -M main
git remote add origin https://github.com/<your-account>/doc-summary.git
git push -u origin main
```

推送前建议自查：

- [ ] `SKILL.md` frontmatter 可被 YAML 解析，`name` 与仓库目录名一致
- [ ] `description` 明确写出了触发场景，长度适中（建议 50–200 字）
- [ ] `scripts/` 内脚本在干净环境下可独立运行
- [ ] `.gitignore` 已覆盖 `__pycache__/`、虚拟环境、编辑器配置
- [ ] README 中的安装与使用命令与实际行为一致

## 许可证

本项目采用 [MIT License](LICENSE)。
