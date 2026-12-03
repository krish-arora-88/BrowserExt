flowchart TD
    A(["ServiceNow e-mail arrives"]) --> B{"New incident<br/>number?"}
    B -- Yes --> C["Incident created<br/>from the e-mail"]
    B -- No --> U["Update waits:<br/>MIMT sees old vs new"]
    U --> M["MIMT accepts, dismisses<br/>or edits"]
    C --> AI["AI assesses"]
    M -. "Re-run assessment<br/>(MIMT's choice)" .-> AI

    AI -- Reportable --> D
    AI -- Not reportable --> N1

    subgraph REP [" "]
        D["AI drafts notification"] --> L1["1LOD reviews draft"]
        L1 -- Approve --> L2["2LOD reviews draft"]
        L2 -- Approve --> REG(["Send to Reg Relations"])
        L1 -. Re-draft .-> D
        L2 -. Send back .-> L1
    end

    subgraph NREP [" "]
        N1["1LOD reviews<br/>not-reportable decision"] -- Approve --> N2["2LOD reviews<br/>not-reportable decision"]
        N2 -- Approve --> RP(["Closed:<br/>not reportable"])
    end

    N1 -. "Override:<br/>either LOD" .-> D
    L1 -. Reject .-> N2
    L2 -. Reject .-> RP

    classDef system fill:#dbe7fb,stroke:#4f7fd9,color:#1a3a73
    classDef ai fill:#ece9fd,stroke:#7f77dd,color:#3c3489
    classDef lod fill:#e1f5e6,stroke:#4c9a5f,color:#1d4a28
    classDef mimt fill:#fbf3cf,stroke:#c2a822,color:#5a4b05
    classDef done fill:#ffffff,stroke:#888888,color:#333333
    class A,B,C,U system
    class AI,D ai
    class L1,L2,N1,N2 lod
    class M mimt
    class REG,RP done
    style REP fill:#ffffff,stroke:#ffffff
    style NREP fill:#ffffff,stroke:#ffffff
