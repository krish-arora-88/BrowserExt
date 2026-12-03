flowchart TD
    S(["Incident reaches the<br/>assessment agent"]) --> L{"Location known and<br/>outside US / Global?"}
    L -- Yes --> NR1["Not reportable<br/>by rule, no AI call"]
    L -- "No, or location missing" --> P{"Priority P1?"}
    P -- Yes --> R1["Reportable<br/>by rule, no AI call"]
    P -- No --> Q["AI answers the<br/>four FRB questions"]
    Q --> Q1{"Q1: data or<br/>system impact?"}
    Q1 -- No --> NR2["Not reportable"]
    Q1 -- Yes --> Q2{"Any of Q2 operational,<br/>Q3 financial / reputational,<br/>Q4 systemic risk?"}
    Q2 -- No --> NR2
    Q2 -- Yes --> R2["Reportable"]
    R1 --> DR(["To the drafting agent"])
    R2 --> DR
    NR1 --> LOD(["To 1LOD, then 2LOD,<br/>to confirm or override"])
    NR2 --> LOD

    classDef rule fill:#dbe7fb,stroke:#4f7fd9,color:#1a3a73
    classDef ai fill:#ece9fd,stroke:#7f77dd,color:#3c3489
    classDef yes fill:#e1f5e6,stroke:#4c9a5f,color:#1d4a28
    classDef no fill:#fbe9e7,stroke:#c0624a,color:#6b2414
    classDef done fill:#ffffff,stroke:#888888,color:#333333
    class L,P,Q1,Q2 rule
    class Q ai
    class R1,R2 yes
    class NR1,NR2 no
    class S,DR,LOD done
