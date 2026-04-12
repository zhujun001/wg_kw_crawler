# Military OSINT Data Collection Agent

开源军事情报数据采集 Agent，从公开来源自动采集军事资讯并输出结构化 JSON。

## 数据源

| 来源 | 网址 | 内容覆盖 |
|------|------|----------|
| Defense News | https://www.defensenews.com | 美国及全球国防新闻 |
| Janes | https://www.janes.com/osint-insights/ | 防务与国家安全分析 |
| GlobalSecurity.org | https://www.globalsecurity.org | 全球安全与军事动态 |

## 采集分类

- **军事装备动态** — 武器系统、平台、技术发展
- **演习部署信息** — 军事演习、部署调整
- **部队调动情报** — 兵力调动、基地变化
- **国际军事热点** — 冲突、危机、对峙事件

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置环境变量（可选，用于 LLM 分析）

```bash
cp .env.example .env
# 编辑 .env 填入 OpenRouter API Key
```

### 3. 运行

```bash
# 完整采集（含 LLM 分析）
python main.py

# 仅关键词分类，不调用 LLM
python main.py --no-llm

# 限制采集数量
python main.py --max 20

# 指定输出路径
python main.py -o output/result.json

# 显示详细日志
python main.py -v
```

## 输出格式

```json
{
  "collected_at": "2026-03-24T12:00:00Z",
  "total_articles": 42,
  "sources_summary": {
    "Defense News": 20,
    "Janes": 8,
    "GlobalSecurity.org": 14
  },
  "articles": [
    {
      "title": "Poland eyes benefits of joining GCAP sixth-generation fighter project",
      "url": "https://www.defensenews.com/air-warfare/2026/03/23/...",
      "source": "Defense News",
      "summary": "Polish officials discussed the project with Italian and Japanese stakeholders.",
      "published_date": "",
      "categories": ["military_equipment"],
      "keywords": ["GCAP", "sixth-generation", "fighter", "Poland"],
      "raw_text": ""
    }
  ]
}
```

## 架构

```
military_agent/
├── main.py                 # 主入口
├── requirements.txt
├── .env.example
├── output/                 # JSON 输出目录
└── src/
    ├── config.py           # 配置（数据源、API、分类关键词）
    ├── models.py           # Pydantic 数据模型
    ├── analyzer.py         # LLM 分析 + 关键词分类
    └── scrapers/
        ├── base.py         # 爬虫基类
        ├── defense_news.py # Defense News 爬虫
        ├── janes.py        # Janes 爬虫
        └── global_security.py # GlobalSecurity 爬虫
```

## LLM 集成

通过 [OpenRouter](https://openrouter.ai/) 接入大语言模型，用于：

- 自动分类文章所属情报类别
- 提取军事关键术语
- 生成简洁的文章摘要

未配置 API Key 时，自动回退到基于关键词的规则分类。

## License

MIT
