%%{init: {"flowchart": {"wrappingWidth": 380}}}%%
flowchart TD
    A(["ServiceNow e-mail arrives"]) --> B{"New incident<br/>number?"}
    B -- No --> U["Change waits:<br/>everyone sees old vs new"]
    U --> M["Change is accepted,<br/>dismissed or edited"]
    B -- Yes --> C["Incident created<br/>from the e-mail"]
    C --> AI["Assessment agent<br/>reportable or not reportable"]
    M -. "Re-run assessment<br/>(optional)" .-> AI
    AI --> D["Drafting agent<br/>drafts every incident,<br/>reportable or not"]
    D --> F{"Reportable?"}
    F -- No --> N1
    F -- Yes --> L1

    subgraph NREP [" "]
        N1["1LOD reviews<br/>not-reportable decision"] -- Approve --> N2["2LOD reviews<br/>not-reportable decision"]
        N2 -- Approve --> RP(["Closed:<br/>not reportable"])
    end

    subgraph REP [" "]
        L1["1LOD reviews draft"] -- Approve --> L2["2LOD reviews draft"]
        L2 -- Approve --> REG(["Send to Reg Relations"])
        L2 -. "Send back<br/>with comments" .-> L1
    end

    L1 -. "Re-draft with comments<br/>from both LODs" .-> D
    N1 -. "1LOD overrides" .-> L1
    N2 -. "2LOD overrides" .-> L1
    L1 -. Reject .-> N2
    L2 -. Reject .-> RP
    RP ~~~ OQ
    REG ~~~ OQ["`**Open questions for business**
1. When a later e-mail changes an incident, who accepts, dismisses or edits the change: MIMT, or whoever holds the incident at that moment (1LOD or 2LOD)?
2. Who sends the notification to the regulators (FRB, OCC, ...): Reg Relations by hand, or Anchor AI by e-mail?
3. How do we record that it was sent, and sent right?
4. If ServiceNow updates arrive after sending, do we approve and send an updated notification?`"]

    classDef system fill:#dbe7fb,stroke:#4f7fd9,color:#1a3a73
    classDef ai fill:#ece9fd,stroke:#7f77dd,color:#3c3489
    classDef lod fill:#e1f5e6,stroke:#4c9a5f,color:#1d4a28
    classDef open fill:#fbf3cf,stroke:#c2a822,color:#5a4b05
    classDef done fill:#ffffff,stroke:#888888,color:#333333
    classDef question fill:#fff4e5,stroke:#d08a2a,color:#6b3d05,stroke-dasharray:5 4
    class A,B,C,U,F system
    class AI,D ai
    class L1,L2,N1,N2 lod
    class M open
    class REG,RP done
    class OQ question
    style REP fill:#ffffff,stroke:#ffffff
    style NREP fill:#ffffff,stroke:#ffffff
