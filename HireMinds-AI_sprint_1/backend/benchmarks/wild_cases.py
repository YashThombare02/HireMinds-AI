"""
Hand-written resumes in layouts the generator does not produce, with hand-checked facts.

These exist to catch overfitting: the generated corpus and the parser were written by the same
hands, so a parser can ace it and still fail on a real upload. Each case lists only what a human
reading the resume would state without hesitation. All people and companies are fictional.

gold keys:
  entries   [(title_fragment, company_fragment, "YYYY-MM" start, "YYYY-MM" end or "present")]
  level     highest completed-or-current degree level
  projects  number of projects
  skills    skills that must be found (canonical taxonomy names)
  not_skills skills that must NOT be found
  years     (low, high) acceptable total experience in years as of 2026-12
"""

CASES = [
    {
        "id": "W01_jake_latex",
        "text": """Jordan Blake
+1-415-555-0142 | jordan.blake@example.com | linkedin.com/in/jordanblake | github.com/jblake

Education
Westmark University    Austin, TX
Bachelor of Science in Computer Science    Aug. 2018 -- May 2022

Experience
Software Engineer    Jun. 2022 -- Present
Cobalt Commerce    Seattle, WA
• Built REST APIs in Python and FastAPI serving 3M requests per day
• Migrated PostgreSQL schemas with zero downtime using Docker and Kubernetes
Software Engineer Intern    Jun. 2021 -- Aug. 2021
Larkspur Media    Remote
• Developed React components in TypeScript and added Jest tests

Projects
Gitlytics | Python, Flask, React, PostgreSQL, Docker    June 2020 -- Present
• Developed a full-stack web application with Flask serving a REST API with React as the frontend
• Implemented GitHub OAuth to get data from user's repositories
Simple Paintball | Spigot API, Java, Maven, TravisCI, Git    May 2018 -- May 2020
• Developed a Minecraft server plugin

Technical Skills
Languages: Java, Python, C/C++, SQL (Postgres), JavaScript, HTML/CSS
Frameworks: React, Node.js, Flask, FastAPI
Developer Tools: Git, Docker, Google Cloud Platform, VS Code
""",
        "entries": [("Software Engineer", "Cobalt", "2022-06", "present"), ("Intern", "Larkspur", "2021-06", "2021-08")],
        "level": "bachelor", "projects": 2, "years": (4.0, 4.9),
        "skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Kubernetes", "React", "TypeScript", "Java", "Git"],
        "not_skills": [],
    },
    {
        "id": "W02_indian_fresher",
        "text": """RAHUL KUMAR
Mobile: +91-9876543210    Email: rahulkumar2003@gmail.com
Pune, Maharashtra

CAREER OBJECTIVE
To obtain a challenging position in a reputed organization where I can utilise my skills for growth.

EDUCATIONAL QUALIFICATION
Course            Institute                              Year        Percentage
B.Tech (CSE)      ABC Institute of Technology, Pune      2021-2025   8.2 CGPA
12th (HSC)        XYZ Junior College, Pune               2021        86%
10th (SSC)        PQR High School, Pune                  2019        92%

TECHNICAL SKILLS
Programming Languages: C, C++, Java, Python
Web Technologies: HTML, CSS, JavaScript, React
Databases: MySQL, MongoDB

PROJECTS
1. Online Quiz System
Technologies: Java, MySQL
Description: A web based quiz platform with admin panel and result analytics.
2. Weather App
Technologies: React, JavaScript
Description: Shows weather forecast using a public API.

INTERNSHIP
Web Development Intern - TechSoft Pvt. Ltd. (June 2023 - July 2023)
Worked on the company website using HTML, CSS and JavaScript.

DECLARATION
I hereby declare that the above information is true to the best of my knowledge.
""",
        "entries": [("Intern", "TechSoft", "2023-06", "2023-07")],
        "level": "bachelor", "projects": 2, "years": (0.1, 0.4),
        "skills": ["Java", "Python", "MySQL", "MongoDB", "React", "JavaScript", "HTML", "CSS"],
        "not_skills": ["Go", "R"],
    },
    {
        "id": "W03_senior_exec_paragraph",
        "text": """MARGARET HOLLOWAY
Director of Engineering | New York, NY | margaret.holloway@example.com

PROFESSIONAL SUMMARY
Engineering leader with 18+ years of experience building and scaling platform teams in fintech. Track record of delivering
large migrations to cloud infrastructure while growing organisations from 8 to 60 engineers.

EXPERIENCE
Ironbridge Capital, New York, NY — Director of Engineering                                   2018 – Present
Lead four teams (platform, payments, data, SRE) of 55 engineers. Own the multi-year migration from data centres to AWS.
Reduced infrastructure spend by 31% and cut deploy lead time from two weeks to one day.

Meridian Telecom, Boston, MA — Senior Engineering Manager                                     2013 – 2018
Managed 20 engineers building the billing platform on Java and Oracle. Introduced CI/CD with Jenkins.

Quartz Retail, Chicago, IL — Software Engineer                                                2008 – 2013
Developed order management services in Java and Spring.

EDUCATION
MBA, Booth School of Business, University of Chicago, 2012
B.S. Computer Science, Purdue University, 2008
""",
        "entries": [("Director", "Ironbridge", "2018-01", "present"), ("Manager", "Meridian", "2013-01", "2017-12"), ("Software Engineer", "Quartz", "2008-01", "2012-12")],
        "level": "master", "projects": 0, "years": (17.0, 19.5),
        "skills": ["Amazon Web Services (AWS)", "Java"], "not_skills": [],
    },
    {
        "id": "W04_phd_researcher",
        "text": """Dr. Anika Sorensen
Research Scientist - Machine Learning
anika.sorensen@example.org | Zurich, Switzerland

Summary
Machine learning researcher focused on probabilistic models and NLP.

Education
Ph.D. in Machine Learning, Riverbend University (2015 – 2019)
M.Sc. in Statistics, Kingsfield College (2013 – 2015)
B.Sc. in Mathematics, Kingsfield College (2010 – 2013)

Research Experience
Research Scientist, Brightwave Analytics, Zurich    Sep 2019 – Present
- Built transformer based retrieval models in PyTorch for multilingual search
- Led a team of three researchers; published four papers
Postdoctoral Fellow, Riverbend University    Jan 2019 – Aug 2019
- Developed Bayesian models in Python and Stan

Publications
- Sorensen, A. et al. (2022). Retrieval at scale. NeurIPS.

Technical Skills
Python, PyTorch, TensorFlow, SQL, Scikit-Learn, NumPy, Natural Language Processing
""",
        "entries": [("Research Scientist", "Brightwave", "2019-09", "present"), ("Postdoctoral", "Riverbend", "2019-01", "2019-08")],
        "level": "doctorate", "projects": 0, "years": (7.0, 8.2),
        "skills": ["Python", "PyTorch", "TensorFlow", "SQL", "Scikit-Learn", "NumPy"], "not_skills": [],
    },
    {
        "id": "W05_no_headings_prose",
        "text": """Tessa Whitlock - Backend Developer
tessa@example.com  |  Kochi

I am a backend developer. Since March 2019 I have worked at Opaline Networks (Kochi) as a Backend Developer building
payment microservices in Java and Spring Boot with PostgreSQL and Kafka. From June 2016 to February 2019 I was a Software
Engineer at Fernhill Insurance where I maintained claims systems written in Java and Oracle.

I hold a B.E. in Computer Engineering from Lakeshore Engineering College (2016).
""",
        "entries": [("Backend Developer", "Opaline", "2019-03", "present"), ("Software Engineer", "Fernhill", "2016-06", "2019-02")],
        "level": "bachelor", "projects": 0, "years": (9.5, 10.8),
        "skills": ["Java", "Spring Boot", "PostgreSQL", "Apache Kafka"], "not_skills": [],
    },
    {
        "id": "W06_contract_gaps",
        "text": """Samir Haddad
Freelance Full Stack Developer
samir.haddad@example.com

WORK HISTORY

Full Stack Developer (Contract) – Halcyon Health Systems
03/2024 – Present
• Delivering a patient portal with Next.js, Node.js and MongoDB

Frontend Developer (Contract) – Sablefin Games
05/2022 – 11/2022
• Built admin dashboards using Vue.js and Tailwind CSS

Web Developer – Pinecrest Education
09/2019 – 02/2022
• Maintained WordPress and PHP sites and built a Laravel booking system

EDUCATION
Bachelor of Science, Information Technology – Ashford Technical University – 2019
""",
        "entries": [("Full Stack", "Halcyon", "2024-03", "present"), ("Frontend", "Sablefin", "2022-05", "2022-11"), ("Web Developer", "Pinecrest", "2019-09", "2022-02")],
        "level": "bachelor", "projects": 0, "years": (5.5, 6.3),
        "skills": ["Next.js", "Node.js", "MongoDB", "Vue.js", "Tailwind CSS", "WordPress", "PHP", "Laravel"], "not_skills": [],
    },
    {
        "id": "W07_nontech_sales",
        "text": """PRIYA NAIR
Sales Manager | Mumbai | priya.nair@example.com | +91 98200 11122

PROFILE
Result oriented sales professional with 9 years of experience in B2B software sales and account management.

WORK EXPERIENCE
Regional Sales Manager, Atlas Freight Tech                         Apr 2020 – Present
- Grew regional revenue from 4 crore to 11 crore in three years
- Managed a team of 12 sales executives using Salesforce for pipeline tracking
Senior Sales Executive, Zephyr Logistics                           Jul 2016 – Mar 2020
- Closed enterprise accounts and exceeded quota for 14 consecutive quarters

EDUCATION
MBA (Marketing), Silverlake School of Technology, 2016
B.Com, Mumbai University, 2014

SKILLS
Salesforce, Microsoft Excel, Negotiation, Stakeholder Management, HubSpot
""",
        "entries": [("Sales Manager", "Atlas", "2020-04", "present"), ("Sales Executive", "Zephyr", "2016-07", "2020-03")],
        "level": "master", "projects": 0, "years": (10.0, 10.9),
        "skills": ["Salesforce", "Microsoft Excel", "HubSpot"], "not_skills": ["Java", "Python"],
    },
    {
        "id": "W08_allcaps_dense",
        "text": """VIKRAM DESAI
SENIOR DEVOPS ENGINEER
vikram.desai@example.com • +91 90000 55512 • Hyderabad

SUMMARY
DevOps engineer with 8 years of experience automating infrastructure.

TECHNICAL SKILLS
CLOUD: AWS, AZURE, GCP | CONTAINERS: DOCKER, KUBERNETES, HELM | IAC: TERRAFORM, ANSIBLE | CI/CD: JENKINS, GITHUB ACTIONS, ARGO CD
MONITORING: PROMETHEUS, GRAFANA, DATADOG | SCRIPTING: BASH, PYTHON

PROFESSIONAL EXPERIENCE
SENIOR DEVOPS ENGINEER — LUMEN ROBOTICS                                   JAN 2021 – PRESENT
• Manage 40+ microservices on EKS; cut cluster cost by 28% using Karpenter and spot instances
• Built reusable Terraform modules adopted by nine teams
DEVOPS ENGINEER — CEDARPOINT SYSTEMS                                      AUG 2017 – DEC 2020
• Implemented CI/CD pipelines in Jenkins; introduced Prometheus and Grafana monitoring

EDUCATION
B.TECH — ELECTRONICS AND COMMUNICATION ENGINEERING — ASHFORD TECHNICAL UNIVERSITY — 2017
""",
        "entries": [("DEVOPS", "LUMEN", "2021-01", "present"), ("DEVOPS", "CEDARPOINT", "2017-08", "2020-12")],
        "level": "bachelor", "projects": 0, "years": (9.0, 10.0),
        "skills": ["Amazon Web Services (AWS)", "Docker", "Kubernetes", "Terraform", "Ansible", "Prometheus", "Grafana", "Python", "Helm"], "not_skills": [],
    },
    {
        "id": "W09_student_seasons",
        "text": """Ava Lindqvist
ava.lindqvist@example.edu | Boston, MA

EDUCATION
Riverbend University, Boston MA
B.S. in Computer Science, Expected May 2027    GPA: 3.8/4.0
Relevant coursework: Data Structures, Operating Systems, Machine Learning

EXPERIENCE
Software Engineering Intern, Tessera Labs                              Summer 2025
- Added feature flags to a Go microservice and wrote integration tests
Research Assistant, Riverbend University                               Sep 2024 - May 2025
- Cleaned datasets with Python and pandas for a campus energy study

PROJECTS
CampusMap
Interactive map of campus buildings built with React and Mapbox.
BudgetBuddy - Android app in Kotlin with Room database

SKILLS
Python, Go, Kotlin, React, SQL, Git
""",
        "entries": [("Intern", "Tessera", "2025-06", "2025-08"), ("Research Assistant", "Riverbend", "2024-09", "2025-05")],
        "level": "bachelor", "projects": 2, "years": (0.8, 1.3),
        "skills": ["Python", "Go", "Kotlin", "React", "SQL", "Git"], "not_skills": [],
    },
    {
        "id": "W10_hyphenated_pdf_text",
        "text": """Carlos Mendes
Full Stack Engineer
carlos.mendes@example.com | Lisbon, Portugal

Experience
Full Stack Engineer – Fernhill Insurance, Lisbon                      Feb 2020 – Present
• Designed and implemented a customer self-service portal with Angu-
lar and Node.js, reducing call-centre volume by 18%
• Introduced automated end-to-end testing with Cypress and Playwright
Junior Developer – Marlowe Software, Porto                           Sep 2017 – Jan 2020
• Maintained ASP.NET services and SQL Server stored procedures

Education
Licenciatura in Informatics Engineering, University of Porto, 2017

Skills
Angular, TypeScript, Node.js, ASP.NET, SQL Server, Cypress, Playwright
""",
        "entries": [("Full Stack", "Fernhill", "2020-02", "present"), ("Junior", "Marlowe", "2017-09", "2020-01")],
        "level": None, "projects": 0, "years": (9.0, 9.9),
        "skills": ["Angular", "TypeScript", "Node.js", "Cypress", "Playwright"], "not_skills": [],
    },
    {
        "id": "W11_year_only_dates",
        "text": """Neha Kulkarni
Data Analyst, Pune

EXPERIENCE
Data Analyst - Brightwave Analytics, 2021 - Present
Built Power BI dashboards and SQL reports for the retail team.
Junior Analyst - Quartz Retail, 2018 - 2021
Prepared weekly sales reports in Excel.

EDUCATION
B.Sc. Statistics, Kingsfield College, 2018

SKILLS
SQL, Power BI, Microsoft Excel, Python
""",
        "entries": [("Data Analyst", "Brightwave", "2021-01", "present"), ("Junior", "Quartz", "2018-01", "2020-12")],
        "level": "bachelor", "projects": 0, "years": (7.0, 9.1),
        "skills": ["SQL", "Power BI", "Microsoft Excel", "Python"], "not_skills": [],
    },
    {
        "id": "W12_skills_in_table_text",
        "text": """Oluwaseun Adeyemi
Android Developer
seun.adeyemi@example.com | Lagos, Nigeria | github.com/seunad

Summary
Android developer with five years of experience shipping consumer apps to Google Play.

Professional Experience

Android Developer
Opaline Networks, Lagos
January 2022 – Present
Led the rewrite of the flagship app from Java to Kotlin with Jetpack Compose. Integrated Firebase and Retrofit.

Junior Android Developer
Sablefin Games, Lagos
October 2019 – December 2021
Built casual games using Unity and C#.

Education
B.Eng. Electrical Engineering, University of Lagos, 2019

Technical Skills
Kotlin | Java | Jetpack Compose | Firebase | Retrofit | Unity | C#
""",
        "entries": [("Android Developer", "Opaline", "2022-01", "present"), ("Junior", "Sablefin", "2019-10", "2021-12")],
        "level": "bachelor", "projects": 0, "years": (7.0, 7.9),
        "skills": ["Kotlin", "Java", "Jetpack Compose", "Firebase", "Retrofit", "Unity", "C#"], "not_skills": [],
    },
]
