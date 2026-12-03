flowchart TD
    A["ServiceNow e-mail arrives<br/>in the app's mailbox"] --> B{"New incident number?<br/>Fixed rules, no AI"}
    B -- No --> U["Update waits;<br/>MIMT can see versions side-by-side"]
    U --> M["MIMT accepts, dismisses<br/>or edits manually"]
    M --> R["Run assessment again?<br/>MIMT's choice"]
    B -- Yes --> C["Incident created<br/>from the e-mail"]
    C --> AI{"AI assesses"}
    R -- Yes --> AI
    AI -- Reportable --> D["AI drafts the notification"]
    AI -- Not reportable --> N1{"1LOD reviews<br/>not-reportable decision"}
    N1 -- Approves --> N2{"2LOD reviews<br/>not-reportable decision"}
    N2 -- Approves --> RP(["Rejected pile<br/>closed as not reportable"])
    N1 -- "Override: flag as reportable" --> D
    N2 -- "Override: flag as reportable" --> D
    D --> L1{"1LOD reviews draft"}
    L1 -- "Add feedback and re-draft" --> D
    L1 -- Approve --> L2{"2LOD reviews draft"}
    L1 -- Reject --> N2
    L2 -- Send back --> L1
    L2 -- Reject --> RP
    L2 -- Approve --> REG(["Send to Reg Relations"])

    classDef system fill:#4f7fd9,stroke:#2f5aa8,color:#ffffff
    classDef review fill:#9fd68a,stroke:#5c9a45,color:#1d3a12
    classDef mimt fill:#e6dc6a,stroke:#a89d2a,color:#3a3505
    classDef endpoint fill:#ffffff,stroke:#888888,color:#333333
    class A,C,D,U system
    class B,AI,L1,L2,N1,N2 review
    class M,R mimt
    class RP,REG endpoint
