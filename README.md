%%{init: {"flowchart": {"wrappingWidth": 320}}}%%
flowchart TD
    S(["Incident reaches the<br/>assessment agent"]) --> LK{"Location<br/>known?"}
    LK -- No --> P{"Priority P1?"}
    LK -- Yes --> LU{"US or<br/>Global?"}
    LU -- Yes --> P
    P -- "Yes, by rule.<br/>AI still assesses it: red flag<br/>for 1LOD if it finds no impact" --> R["Reportable:<br/>to the drafting agent"]
    P -- No --> Q["AI answers the four FRB questions:<br/>Q1 data or system impact<br/>Q2 operational impact<br/>Q3 financial or reputational impact<br/>Q4 systemic risk"]
    Q --> D{"Q1 yes, and any<br/>of Q2 to Q4 yes?"}
    D -- Yes --> R
    D -- No --> NR["Not reportable:<br/>1LOD, then 2LOD confirm"]
    LU -- No --> NR

    classDef rule fill:#dbe7fb,stroke:#4f7fd9,color:#1a3a73
    classDef ai fill:#ece9fd,stroke:#7f77dd,color:#3c3489
    classDef yes fill:#e1f5e6,stroke:#4c9a5f,color:#1d4a28
    classDef no fill:#fbe9e7,stroke:#c0624a,color:#6b2414
    classDef done fill:#ffffff,stroke:#888888,color:#333333
    class LK,LU,P,D rule
    class Q ai
    class R yes
    class NR no
    class S done
