---- MODULE TraceVKit ----
EXTENDS Naturals, Sequences, TraceData

RunIds == 1..MaxRun
RunStates == {"absent", "queued", "running", "done", "interrupted"}
Outcomes == {"none", "PASS", "FAIL", "BLOCKED"}
Verdicts == {"BLOCKED", "REJECTED", "READY"}
Decisions == {"none", "allow", "block"}

VARIABLES pc, runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
          workerAlive, containerAlive, lockHeld, evidencePtr, sourceRev,
          approvedDigest, gateVerdict, sessionStarted, lastDecision,
          lastBypass, bypassLogged

traceVars == <<pc, runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
               workerAlive, containerAlive, lockHeld, evidencePtr, sourceRev,
               approvedDigest, gateVerdict, sessionStarted, lastDecision,
               lastBypass, bypassLogged>>

FreshPassWith(evPtr, rState, rOutcome, rSource, sRev) ==
    /\ evPtr > 0
    /\ rState[evPtr] = "done"
    /\ rOutcome[evPtr] = "PASS"
    /\ rSource[evPtr] = sRev

ComputeGate(appDig, evPtr, rState, rOutcome, rSource, sRev) ==
    IF appDig = 0 THEN "REJECTED"
    ELSE IF FreshPassWith(evPtr, rState, rOutcome, rSource, sRev) THEN "READY"
    ELSE "BLOCKED"

TraceInit ==
    /\ pc = 1
    /\ runState = [r \in RunIds |-> "absent"]
    /\ runSource = [r \in RunIds |-> 0]
    /\ runOutcome = [r \in RunIds |-> "none"]
    /\ cancelReq = [r \in RunIds |-> FALSE]
    /\ cancelledWhileQueued = [r \in RunIds |-> FALSE]
    /\ workerAlive = [r \in RunIds |-> FALSE]
    /\ containerAlive = [r \in RunIds |-> FALSE]
    /\ lockHeld = FALSE
    /\ evidencePtr = 0
    /\ sourceRev = 1
    /\ approvedDigest = 0
    /\ gateVerdict = "REJECTED"
    /\ sessionStarted = FALSE
    /\ lastDecision = "none"
    /\ lastBypass = FALSE
    /\ bypassLogged = FALSE

StepClientAccept ==
    /\ approvedDigest' = 1
    /\ gateVerdict' = ComputeGate(1, evidencePtr, runState, runOutcome, runSource, sourceRev)
    /\ lastDecision' = "none"
    /\ lastBypass' = FALSE
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   workerAlive, containerAlive, lockHeld, evidencePtr, sourceRev,
                   sessionStarted, bypassLogged>>

StepClientEditSource ==
    /\ sourceRev < MaxRev
    /\ sourceRev' = sourceRev + 1
    /\ gateVerdict' = ComputeGate(approvedDigest, evidencePtr, runState, runOutcome, runSource, sourceRev + 1)
    /\ lastDecision' = "none"
    /\ lastBypass' = FALSE
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   workerAlive, containerAlive, lockHeld, evidencePtr, approvedDigest,
                   sessionStarted, bypassLogged>>

StepClientSubmit(r) ==
    /\ r \in RunIds
    /\ runState[r] = "absent"
    /\ runState' = [runState EXCEPT ![r] = "queued"]
    /\ runSource' = [runSource EXCEPT ![r] = sourceRev]
    /\ cancelReq' = [cancelReq EXCEPT ![r] = FALSE]
    /\ cancelledWhileQueued' = [cancelledWhileQueued EXCEPT ![r] = FALSE]
    /\ UNCHANGED <<runOutcome, workerAlive, containerAlive, lockHeld, evidencePtr,
                   sourceRev, approvedDigest, gateVerdict, sessionStarted,
                   lastDecision, lastBypass, bypassLogged>>

StepClientCancel(r) ==
    /\ r \in RunIds
    /\ runState[r] \in {"queued", "running"}
    /\ cancelReq' = [cancelReq EXCEPT ![r] = TRUE]
    /\ cancelledWhileQueued' = [cancelledWhileQueued EXCEPT ![r] = (cancelledWhileQueued[r] \/ runState[r] = "queued")]
    /\ UNCHANGED <<runState, runSource, runOutcome, workerAlive, containerAlive, lockHeld,
                   evidencePtr, sourceRev, approvedDigest, gateVerdict, sessionStarted,
                   lastDecision, lastBypass, bypassLogged>>

StepWorkerStart(r) ==
    /\ r \in RunIds
    /\ runState[r] = "queued"
    /\ ~cancelReq[r]
    /\ runState' = [runState EXCEPT ![r] = "running"]
    /\ workerAlive' = [workerAlive EXCEPT ![r] = TRUE]
    /\ containerAlive' = [containerAlive EXCEPT ![r] = TRUE]
    /\ UNCHANGED <<runSource, runOutcome, cancelReq, cancelledWhileQueued, lockHeld,
                   evidencePtr, sourceRev, approvedDigest, gateVerdict, sessionStarted,
                   lastDecision, lastBypass, bypassLogged>>

StepWorkerFastBlock(r) ==
    /\ r \in RunIds
    /\ runState[r] \in {"absent", "queued"}
    /\ LET nextState == [runState EXCEPT ![r] = "done"]
           nextOutcome == [runOutcome EXCEPT ![r] = "BLOCKED"]
       IN /\ runState' = nextState
          /\ runSource' = [runSource EXCEPT ![r] = IF runSource[r] = 0 THEN sourceRev ELSE runSource[r]]
          /\ runOutcome' = nextOutcome
          /\ workerAlive' = [workerAlive EXCEPT ![r] = FALSE]
          /\ containerAlive' = [containerAlive EXCEPT ![r] = FALSE]
          /\ gateVerdict' = ComputeGate(approvedDigest, evidencePtr, nextState, nextOutcome, runSource, sourceRev)
          /\ lastDecision' = "none"
          /\ lastBypass' = FALSE
    /\ UNCHANGED <<cancelReq, cancelledWhileQueued, lockHeld, evidencePtr,
                   sourceRev, approvedDigest, sessionStarted, bypassLogged>>

StepWorkerComplete(r, res) ==
    /\ r \in RunIds
    /\ runState[r] = "running"
    /\ workerAlive[r]
    /\ res \in {"PASS", "FAIL", "BLOCKED"}
    /\ LET nextState == [runState EXCEPT ![r] = "done"]
           nextOutcome == [runOutcome EXCEPT ![r] = res]
           nextPtr == IF res = "PASS" THEN r ELSE evidencePtr
       IN /\ runState' = nextState
          /\ runOutcome' = nextOutcome
          /\ workerAlive' = [workerAlive EXCEPT ![r] = FALSE]
          /\ containerAlive' = [containerAlive EXCEPT ![r] = FALSE]
          /\ evidencePtr' = nextPtr
          /\ gateVerdict' = ComputeGate(approvedDigest, nextPtr, nextState, nextOutcome, runSource, sourceRev)
          /\ lastDecision' = "none"
          /\ lastBypass' = FALSE
    /\ UNCHANGED <<runSource, cancelReq, cancelledWhileQueued, lockHeld,
                   sourceRev, approvedDigest, sessionStarted, bypassLogged>>

StepWorkerCrash(r) ==
    /\ r \in RunIds
    /\ runState[r] = "running"
    /\ workerAlive[r]
    /\ workerAlive' = [workerAlive EXCEPT ![r] = FALSE]
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   containerAlive, lockHeld, evidencePtr, sourceRev, approvedDigest,
                   gateVerdict, sessionStarted, lastDecision, lastBypass, bypassLogged>>

StepWorkerCleanupCrash(r) ==
    /\ r \in RunIds
    /\ runState[r] = "running"
    /\ ~workerAlive[r]
    /\ runState' = [runState EXCEPT ![r] = "interrupted"]
    /\ containerAlive' = [containerAlive EXCEPT ![r] = FALSE]
    /\ UNCHANGED <<runSource, runOutcome, cancelReq, cancelledWhileQueued, workerAlive,
                   lockHeld, evidencePtr, sourceRev, approvedDigest, gateVerdict,
                   sessionStarted, lastDecision, lastBypass, bypassLogged>>

StepStoreAcquireLock ==
    /\ ~lockHeld
    /\ lockHeld' = TRUE
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   workerAlive, containerAlive, evidencePtr, sourceRev, approvedDigest,
                   gateVerdict, sessionStarted, lastDecision, lastBypass, bypassLogged>>

StepStoreReleaseLock ==
    /\ lockHeld
    /\ lockHeld' = FALSE
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   workerAlive, containerAlive, evidencePtr, sourceRev, approvedDigest,
                   gateVerdict, sessionStarted, lastDecision, lastBypass, bypassLogged>>

StepHookSessionStart ==
    /\ sessionStarted' = TRUE
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   workerAlive, containerAlive, lockHeld, evidencePtr, sourceRev,
                   approvedDigest, gateVerdict, lastDecision, lastBypass, bypassLogged>>

StepHookStop(stopHookActive, observedDecision, observedVerdict) ==
    /\ observedVerdict = gateVerdict
    /\ LET cleanReady == gateVerdict = "READY"
           allowed == cleanReady \/ stopHookActive
           expectedDecision == IF allowed THEN "allow" ELSE "block"
           bypassUsed == allowed /\ stopHookActive /\ ~cleanReady
       IN /\ observedDecision = expectedDecision
          /\ lastDecision' = observedDecision
          /\ lastBypass' = bypassUsed
          /\ bypassLogged' = IF bypassUsed THEN TRUE ELSE bypassLogged
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   workerAlive, containerAlive, lockHeld, evidencePtr, sourceRev,
                   approvedDigest, gateVerdict, sessionStarted>>

StepGateObserve(observedVerdict) ==
    /\ observedVerdict = gateVerdict
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   workerAlive, containerAlive, lockHeld, evidencePtr, sourceRev,
                   approvedDigest, gateVerdict, sessionStarted, lastDecision,
                   lastBypass, bypassLogged>>

TraceStep ==
    /\ pc <= Len(Trace)
    /\ LET ev == Trace[pc]
       IN CASE ev.action = "ClientAccept" -> StepClientAccept
            [] ev.action = "ClientEditSource" -> StepClientEditSource
            [] ev.action = "ClientSubmit" -> StepClientSubmit(ev.run)
            [] ev.action = "ClientCancel" -> StepClientCancel(ev.run)
            [] ev.action = "WorkerStart" -> StepWorkerStart(ev.run)
            [] ev.action = "WorkerFastBlock" -> StepWorkerFastBlock(ev.run)
            [] ev.action = "WorkerComplete" -> StepWorkerComplete(ev.run, ev.res)
            [] ev.action = "WorkerCrash" -> StepWorkerCrash(ev.run)
            [] ev.action = "WorkerCleanupCrash" -> StepWorkerCleanupCrash(ev.run)
            [] ev.action = "StoreAcquireLock" -> StepStoreAcquireLock
            [] ev.action = "StoreReleaseLock" -> StepStoreReleaseLock
            [] ev.action = "HookSessionStart" -> StepHookSessionStart
            [] ev.action = "HookStop" -> StepHookStop(ev.bypass, ev.decision, ev.verdict)
            [] ev.action = "GateObserve" -> StepGateObserve(ev.verdict)
            [] OTHER -> FALSE
    /\ pc' = pc + 1

TraceDone ==
    /\ pc = Len(Trace) + 1
    /\ UNCHANGED traceVars

TraceNext == TraceStep \/ TraceDone

TraceSpec == TraceInit /\ [][TraceNext]_traceVars

TypeOK ==
    /\ pc \in 1..(Len(Trace) + 1)
    /\ runState \in [RunIds -> RunStates]
    /\ runSource \in [RunIds -> 0..MaxRev]
    /\ runOutcome \in [RunIds -> Outcomes]
    /\ cancelReq \in [RunIds -> BOOLEAN]
    /\ cancelledWhileQueued \in [RunIds -> BOOLEAN]
    /\ workerAlive \in [RunIds -> BOOLEAN]
    /\ containerAlive \in [RunIds -> BOOLEAN]
    /\ lockHeld \in BOOLEAN
    /\ evidencePtr \in 0..MaxRun
    /\ sourceRev \in 1..MaxRev
    /\ approvedDigest \in {0, 1}
    /\ gateVerdict \in Verdicts
    /\ sessionStarted \in BOOLEAN
    /\ lastDecision \in Decisions
    /\ lastBypass \in BOOLEAN
    /\ bypassLogged \in BOOLEAN

CancelledQueuedNeverStarts ==
    \A r \in RunIds : cancelledWhileQueued[r] =>
        /\ runState[r] # "running"
        /\ ~workerAlive[r]

SourceDriftInvalidatesFreshPass ==
    (evidencePtr > 0 /\ runSource[evidencePtr] # sourceRev) =>
        gateVerdict # "READY"

CrashLeavesNoOrphanContainer ==
    \A r \in RunIds : runState[r] = "interrupted" => ~containerAlive[r]

GateNeverReadyWithStaleOrUnapproved ==
    gateVerdict = "READY" =>
        /\ approvedDigest = 1
        /\ evidencePtr > 0
        /\ runState[evidencePtr] = "done"
        /\ runOutcome[evidencePtr] = "PASS"
        /\ runSource[evidencePtr] = sourceRev

StopBlockedUnlessReadyOrBypass ==
    (lastDecision = "allow" /\ gateVerdict # "READY") => lastBypass

BypassAlwaysRecordedInTelemetry ==
    lastBypass => bypassLogged

====
