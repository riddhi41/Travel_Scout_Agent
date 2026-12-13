import re

ALIASES = {
    "Roadmap": ["roadmapping"],
    "PostgreSQL": ["postgres", "postgre sql"],
    "JavaScript": ["js", "java script"],
    "TypeScript": ["ts"],
    "Node.js": ["nodejs", "node js"],
    "React": ["reactjs", "react.js"],
    "Machine learning": ["ML"],
    "Kubernetes": ["k8s"],
    "Amazon Web Services": ["AWS"],
    "Google Cloud": ["GCP"],
    "Power BI": ["powerbi"],
    "Excel": ["Microsoft Excel"],
    "A/B testing": ["a/b tests", "ab testing"],
    "Go": ["golang"],
    "C++": [],
    "C#": [],
    "CI/CD": [],
}
for name in [
    "SQL",
    "MySQL",
    "MongoDB",
    "Python",
    "Java",
    "Rust",
    "Scala",
    "HTML",
    "CSS",
    "Vue",
    "Angular",
    "Django",
    "Ruby",
    "Spark",
    "Hadoop",
    "Kafka",
    "Airflow",
    "Azure",
    "Terraform",
    "Linux",
    "Docker",
    "Git",
    "Redis",
    "Snowflake",
    "Tableau",
    "Looker",
    "Pandas",
    "NumPy",
    "PyTorch",
    "TensorFlow",
    "LLMs",
    "NLP",
    "Deep learning",
    "Statistics",
    "Data analysis",
    "Data modeling",
    "Data visualization",
    "ETL",
    "Analytics",
    "Figma",
    "Prototyping",
    "User research",
    "UX",
    "UI design",
    "Product strategy",
    "Product management",
    "Experimentation",
    "Agile",
    "Scrum",
    "Jira",
    "Project management",
    "Salesforce",
    "HubSpot",
    "CRM",
    "Prospecting",
    "Negotiation",
    "Forecasting",
    "Financial modeling",
    "Accounting",
    "AutoCAD",
    "Revit",
    "SolidWorks",
    "CPR",
    "Patient care",
    "Clinical research",
    "Distributed systems",
    "Infrastructure",
    "Data pipelines",
    "System design",
    "Product development",
    "Product design",
    "Roadmap",
    "Customer research",
    "Market research",
    "Go-to-market",
    "Product analytics",
]:
    ALIASES.setdefault(name, [])

NAMES = {a.casefold(): k for k, aliases in ALIASES.items() for a in [k, *aliases]}
PATTERN = re.compile(
    r"(?<![\w+#])(?:" + "|".join(map(re.escape, sorted(NAMES, key=len, reverse=True))) + r")(?![\w+#])",
    re.IGNORECASE,
)


def keywords(text):
    return sorted({NAMES[x.casefold()] for x in PATTERN.findall(text) if x.casefold() != "go" or x == "Go"})


def canonical(names):
    cleaned = {}
    for name in names:
        name = name.strip()
        if name and len(name) <= 50:
            cleaned[name.casefold()] = NAMES.get(name.casefold(), name.casefold())
    return sorted(set(cleaned.values()))
