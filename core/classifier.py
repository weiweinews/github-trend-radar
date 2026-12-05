"""自动分类：11 类内置关键词规则，按 标题/topic/简介/README 加权打分。"""
from __future__ import annotations

from typing import Any, Dict, List

from .model import DEFAULT_CATEGORIES, Rule


def default_rules() -> List[Rule]:
    kw = {
        "运维&基础设施": [
            "devops", "kubernetes", "k8s", "docker", "terraform", "ansible", "helm",
            "nginx", "linux", "shell", "bash", "infrastructure", "deployment", "ci/cd",
            "jenkins", "github actions", "运维", "容器", "部署",
        ],
        "网络安全": [
            "security", "pentest", "vulnerability", "exploit", "malware", "firewall",
            "waf", "nmap", "burp", "cve", "encrypt", "crypto", "渗透", "安全", "漏洞",
            "入侵检测", "逆向",
        ],
        "AI大模型/推理": [
            "llm", "gpt", "transformer", "pytorch", "tensorflow", "inference", "rag",
            "langchain", "ollama", "diffusion", "stable diffusion", "neural", "deep learning",
            "machine learning", "ai agent", "大模型", "推理", "机器学习", "深度学习", "人工智能",
        ],
        "前端": [
            "react", "vue", "angular", "svelte", "javascript", "typescript", "css",
            "tailwind", "vite", "webpack", "frontend", "ui component", "web app",
            "前端", "组件库", "小程序",
        ],
        "后端": [
            "api", "backend", "server", "microservice", "grpc", "restful", "spring",
            "django", "flask", "fastapi", "node.js", "golang", "rust", "java",
            "后端", "微服务", "服务端",
        ],
        "金融量化": [
            "trading", "quant", "stock", "finance", "backtest", "exchange", "crypto trading",
            "algorithm trading", "financial", "量化", "交易", "股票", "回测", "金融",
        ],
        "新闻资讯": [
            "news", "rss", "feed", "headline", "newspaper", "article", "newsletter",
            "新闻", "资讯", "阅读器",
        ],
        "存储数据库": [
            "database", "postgres", "mysql", "sqlite", "redis", "mongodb", "clickhouse",
            "storage", "object storage", "db", "nosql", "数据库", "存储",
        ],
        "监控可观测": [
            "monitoring", "observability", "prometheus", "grafana", "metrics", "logging",
            "tracing", "opentelemetry", "alert", "dashboard", "监控", "可观测", "日志", "告警",
        ],
        "低代码": [
            "low-code", "lowcode", "no-code", "nocode", "workflow", "form builder",
            "拖拽", "低代码", "无代码", "可视化搭建",
        ],
    }
    rules = [Rule(category=c, keywords=kw.get(c, [])) for c in DEFAULT_CATEGORIES if c != "其他"]
    rules.append(Rule(category="其他", keywords=[]))
    return rules


def rule_to_dicts(rules: List[Rule]) -> List[Dict[str, Any]]:
    return [r.to_dict() for r in rules]


def rules_from_dicts(data: List[Dict[str, Any]]) -> List[Rule]:
    if not isinstance(data, list):
        return default_rules()
    out = [Rule.from_dict(d) for d in data if isinstance(d, dict)]
    cats = {r.category for r in out}
    for c in DEFAULT_CATEGORIES:
        if c not in cats:
            out.append(Rule(category=c, keywords=[]))
    return out


def classify(repo: Any, rules: List[Rule]) -> str:
    """按加权分选中得分最高的分类。权重：名称 4 / topic 3 / 简介 2 / README 1。"""
    name = (getattr(repo, "name", "") or "").lower()
    full_name = (getattr(repo, "full_name", "") or "").lower()
    description = (getattr(repo, "description", "") or "").lower()
    readme = (getattr(repo, "readme_excerpt", "") or "").lower()
    topics = " ".join(getattr(repo, "topics", []) or []).lower()

    best_cat, best_score = "其他", 0
    for rule in rules:
        if rule.category == "其他":
            continue
        score = 0
        for kw in rule.keywords:
            k = kw.lower().strip()
            if not k:
                continue
            if k in name or k in full_name:
                score += 4
            if k in topics:
                score += 3
            if k in description:
                score += 2
            if k in readme:
                score += 1
        if score > best_score:
            best_cat, best_score = rule.category, score
    return best_cat


def classify_all(repos: List[Any], rules: List[Rule]) -> None:
    for r in repos:
        if not getattr(r, "manual_category", False):
            r.category = classify(r, rules)
