---- MODULE AgentStopHookProtocol ----
EXTENDS Naturals

CONSTANTS Mutant

Sessions == {1, 2}
StoreStates == {"stale", "running", "fresh_pass", "fresh_blocked"}
HookKinds == {"none", "SessionStart", "Stop", "SubagentStop"}
Decisions == {"none", "allow", "block"}

ExpectedBase(s) == s

VARIABLES sessionStarted, sessionBase, sourceRev, storeState, runStartRev,
          editedDuringRun, lastHook, lastDecision, lastBypass, bypassLogged

vars == <<sessionStarted, sessionBase, sourceRev, storeState, runStartRev,
          editedDuringRun, lastHook, lastDecision, lastBypass, bypassLogged>>

Init ==
    /\ sessionStarted = [s \in Sessions |-> FALSE]
    /\ sessionBase = [s \in Sessions |-> 0]
    /\ sourceRev = [s \in Sessions |-> ExpectedBase(s)]
    /\ storeState = [s \in Sessions |-> "stale"]
    /\ runStartRev = [s \in Sessions |-> 0]
    /\ editedDuringRun = [s \in Sessions |-> FALSE]
    /\ lastHook = [s \in Sessions |-> "none"]
    /\ lastDecision = [s \in Sessions |-> "none"]
    /\ lastBypass = [s \in Sessions |-> FALSE]
    /\ bypassLogged = [s \in Sessions |-> FALSE]

HookSessionStart(s) ==
    /\ s \in Sessions
    /\ ~sessionStarted[s]
    /\ sessionStarted' = [sessionStarted EXCEPT ![s] = TRUE]
    /\ sessionBase' = IF Mutant = "shared_base"
                      THEN [x \in Sessions |-> ExpectedBase(s)]
                      ELSE [sessionBase EXCEPT ![s] = ExpectedBase(s)]
    /\ lastHook' = [lastHook EXCEPT ![s] = "SessionStart"]
    /\ UNCHANGED <<sourceRev, storeState, runStartRev, editedDuringRun,
                   lastDecision, lastBypass, bypassLogged>>

AgentEdit(s) ==
    /\ s \in Sessions
    /\ sessionStarted[s]
    /\ sourceRev[s] = ExpectedBase(s)
    /\ sourceRev' = [sourceRev EXCEPT ![s] = ExpectedBase(s) + 1]
    /\ storeState' = [storeState EXCEPT ![s] =
                        IF storeState[s] = "fresh_pass" THEN "stale" ELSE storeState[s]]
    /\ editedDuringRun' = [editedDuringRun EXCEPT ![s] =
                             (storeState[s] = "running" \/ editedDuringRun[s])]
    /\ lastDecision' = [lastDecision EXCEPT ![s] = "none"]
    /\ lastBypass' = [lastBypass EXCEPT ![s] = FALSE]
    /\ UNCHANGED <<sessionStarted, sessionBase, runStartRev, lastHook, bypassLogged>>

AgentRunCheck(s) ==
    /\ s \in Sessions
    /\ sessionStarted[s]
    /\ storeState[s] # "running"
    /\ storeState' = [storeState EXCEPT ![s] = "running"]
    /\ runStartRev' = [runStartRev EXCEPT ![s] = sourceRev[s]]
    /\ editedDuringRun' = [editedDuringRun EXCEPT ![s] = FALSE]
    /\ lastDecision' = [lastDecision EXCEPT ![s] = "none"]
    /\ lastBypass' = [lastBypass EXCEPT ![s] = FALSE]
    /\ UNCHANGED <<sessionStarted, sessionBase, sourceRev, lastHook, bypassLogged>>

StoreCompleteCheck(s, outcome) ==
    /\ s \in Sessions
    /\ storeState[s] = "running"
    /\ outcome \in {"fresh_pass", "fresh_blocked"}
    /\ LET drifted == sourceRev[s] # runStartRev[s]
           nextStore == IF drifted /\ Mutant # "stale_run_releases"
                        THEN "stale"
                        ELSE outcome
       IN storeState' = [storeState EXCEPT ![s] = nextStore]
    /\ UNCHANGED <<sessionStarted, sessionBase, sourceRev, runStartRev,
                   editedDuringRun, lastHook, lastDecision, lastBypass, bypassLogged>>

AgentRequestStop(s, hookKind, stopHookActive) ==
    /\ s \in Sessions
    /\ sessionStarted[s]
    /\ hookKind \in {"Stop", "SubagentStop"}
    /\ stopHookActive \in BOOLEAN
    /\ LET cleanReady == storeState[s] = "fresh_pass" /\ ~editedDuringRun[s]
           allowed == CASE Mutant = "allow_stale_stop" ->
                               (storeState[s] \in {"fresh_pass", "stale"} \/ stopHookActive)
                        [] Mutant = "stale_run_releases" ->
                               (storeState[s] = "fresh_pass" \/ stopHookActive)
                        [] OTHER ->
                               (cleanReady \/ stopHookActive)
           bypassUsed == allowed /\ stopHookActive /\ ~cleanReady
       IN /\ lastHook' = [lastHook EXCEPT ![s] = hookKind]
          /\ lastDecision' = [lastDecision EXCEPT ![s] = IF allowed THEN "allow" ELSE "block"]
          /\ lastBypass' = [lastBypass EXCEPT ![s] = bypassUsed]
          /\ bypassLogged' = [bypassLogged EXCEPT ![s] =
                                IF bypassUsed /\ Mutant # "unlogged_bypass"
                                THEN TRUE
                                ELSE bypassLogged[s]]
    /\ UNCHANGED <<sessionStarted, sessionBase, sourceRev, storeState,
                   runStartRev, editedDuringRun>>

Next ==
    \/ \E s \in Sessions : HookSessionStart(s)
    \/ \E s \in Sessions : AgentEdit(s)
    \/ \E s \in Sessions : AgentRunCheck(s)
    \/ \E s \in Sessions : StoreCompleteCheck(s, "fresh_pass")
    \/ \E s \in Sessions : StoreCompleteCheck(s, "fresh_blocked")
    \/ \E s \in Sessions, h \in {"Stop", "SubagentStop"}, b \in BOOLEAN :
           AgentRequestStop(s, h, b)

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ sessionStarted \in [Sessions -> BOOLEAN]
    /\ sessionBase \in [Sessions -> 0..2]
    /\ sourceRev \in [Sessions -> 1..3]
    /\ storeState \in [Sessions -> StoreStates]
    /\ runStartRev \in [Sessions -> 0..3]
    /\ editedDuringRun \in [Sessions -> BOOLEAN]
    /\ lastHook \in [Sessions -> HookKinds]
    /\ lastDecision \in [Sessions -> Decisions]
    /\ lastBypass \in [Sessions -> BOOLEAN]
    /\ bypassLogged \in [Sessions -> BOOLEAN]

StopBlockedOnStaleOrBlockedUnlessBypass ==
    \A s \in Sessions :
        (lastDecision[s] = "allow" /\ storeState[s] \in {"stale", "fresh_blocked", "running"}) =>
            lastBypass[s]

BypassAlwaysRecordedInTelemetry ==
    \A s \in Sessions : lastBypass[s] => bypassLogged[s]

ConcurrentSessionDoesNotCorruptBase ==
    \A s \in Sessions : sessionStarted[s] => sessionBase[s] = ExpectedBase(s)

EditAfterRunStartCannotReleaseStop ==
    \A s \in Sessions :
        (editedDuringRun[s] /\ ~lastBypass[s]) => lastDecision[s] # "allow"

====
