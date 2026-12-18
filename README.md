# 肠道小记

> 仓库名：`gut-diary`

一个只保存在本机的个人健康记录小应用。拍一张、填一份短问卷，就能把这次的形态、颜色、频率和身体感受记下来，并在需要时提醒你何时该就医。

> 它只是记录和提醒工具，**不是诊断工具**，不能替代医生。任何页面和模型输出都不会告诉你「得了什么病」。

## 能做什么

- 首页：温暖问候、开始记录、最近三条记录。
- 新建记录：拍照或从相册选择，填写 Bristol 分型、颜色、频率、持续时间、伴随症状和备注。
- 结果页：照片缩略图、一句话摘要、红 flag 提示、可能相关因素、日常建议、就医时机和固定免责声明；支持打印、导出 Markdown、删除单条记录。
- 历史页：按时间倒序查看，带红 flag 标签，可进详情或删除。
- 关于页：说明数据位置、图片处理方式、一键删除全部数据。
- 红 flag 由写死的规则引擎判断，模型不能覆盖。

## 快速开始

```bash
cd stool-journal
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

打开 http://127.0.0.1:8000 。默认是 `ANALYSIS_MODE=mock`，不联网、不需要 API Key。

健康检查：

```bash
curl -s http://127.0.0.1:8000/health
# {"status":"ok","mode":"mock"}
```

## mock 与 real

- `mock`（默认）：结果由本地模板和规则生成，不调用任何外部 API，适合离线体验和测试。
- `real`：把问卷、备注和照片发送到 `.env` 里配置的 OpenAI 兼容多模态服务，由模型生成描述性内容；红 flag 仍然由本地规则决定。

切换到 real 模式：

```dotenv
ANALYSIS_MODE=real
OPENAI_API_KEY=sk-你的密钥
OPENAI_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
OPENAI_MODEL=qwen-vl-max
```

说明：

- 模型必须支持图片输入，否则会回退到本地结果。
- 模型调用失败、返回格式不对，或出现「你得了 / 诊断为 / 确诊 / 患有」等诊断式说法时，应用会自动回退到本地规则结果，并在结果页标注「本地规则生成（AI 暂不可用）」。
- real 模式会把当次照片和问卷内容发送给你配置的模型服务，请自行确认该服务的隐私政策。

## 可选访问口令

默认不启用。设置 `APP_PASSWORD` 后，第一次访问需要输入口令，通过后 30 天内免输：

```dotenv
APP_PASSWORD=给自己看的暗号
```

这只是本地简单门禁，不是完整的账号体系，也不做加密存储。

## 数据与隐私

- SQLite：`data/app.db`
- 图片：`data/uploads/`，文件名随机化
- 上传限制：仅 JPG / PNG / WebP，单张最大 10MB
- 图片会经过 Pillow 重新编码：最长边压到 1280px，自动按 EXIF 方向转正后**剥离全部 EXIF**（包括拍摄地点）
- 删除单条记录时，数据库行和图片文件一起删除
- 关于页的「删除全部数据」会清空数据库和 `data/uploads/` 下的图片

真实使用前请知悉：

- 数据只保存在本机，没有账号、云同步或备份；换设备、清理目录后无法恢复。
- 应用本身不加密数据库；如果设备多人共用，建议开启 `APP_PASSWORD`，并注意操作系统账户权限。
- `data/`、`.env` 已在 `.gitignore` 中排除，不要把它们提交到版本库。

## 测试

```bash
.venv/bin/pytest -q
.venv/bin/python -m compileall app
```

测试覆盖：红 flag 规则、mock 分析结构、real 模式异常与不安全输出回退、无 Key 时的 mock、上传非图片/超大文件被拒、创建/列表/详情/删除、删除时图片同步清理、一键清空、Markdown 导出、HTML 转义、可选口令。

## 界面截图

390×844 的移动端视图，使用的都是 Pillow 生成的抽象占位图，没有真实照片：

- [首页](docs/home.png)
- [结果页（含红 flag 提示）](docs/result.png)

## 目录结构

```text
stool-journal/
├── app/
│   ├── main.py          # FastAPI 路由与页面
│   ├── config.py        # 环境变量配置
│   ├── db.py            # SQLite 存储
│   ├── models.py        # 选项、Pydantic 结构、免责声明
│   ├── rules.py         # 硬编码红 flag 规则
│   ├── analysis.py      # mock / real 分析引擎
│   ├── imaging.py       # 上传校验与图片再编码
│   ├── templates/       # Jinja2 模板
│   └── static/          # 原生 CSS / JS
├── tests/               # pytest
├── data/                # 运行时生成，已忽略
├── docs/                # 可选截图
├── .env.example
├── requirements.txt
└── README.md
```

## 红 flag 规则

- 黑色 / 柏油样便，或勾选「黑便」→ 尽快就医
- 红色 / 带血，或勾选「便血」→ 尽快就医
- 水样便（Bristol 6–7）持续 2 周以上 → 就医
- 发热 + 腹痛 → 就医
- 体重下降 + 持续 2 周以上 → 就医
- 明显脱水或明显乏力 → 尽快就医
- Bristol 7 + 每天多次 → 就医

规则直接写在 `app/rules.py`，不依赖模型，也不能被模型改写。

## 已知限制

- 不是医疗器械，不做诊断、不预测疾病、不给药物剂量。
- mock 结果是一套固定模板，只根据问卷组合措辞，并没有真正「看」照片。
- 照片只用于记录展示；分析描述不能替代医生面诊。
- 单用户、单机 SQLite，没有多用户、分页、搜索、云备份、PWA 或前端框架。
- 没有数据库加密；口令只是简单访问控制。
- 环境没有 Chromium/Playwright 时不会生成截图，不影响应用运行。

## 免责声明

本应用仅用于个人健康观察，不构成医疗诊断。如有不适、症状持续或加重，请及时就医。
