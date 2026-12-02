---- MODULE StoreRunnerLifecycle ----
EXTENDS Naturals

CONSTANTS Mutant

RunIds == {1, 2}
RunStates == {"absent", "queued", "running", "done", "interrupted"}
Outcomes == {"none", "PASS", "FAIL", "BLOCKED"}
Verdicts == {"BLOCKED", "REJECTED", "READY"}

VARIABLES runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
          workerAlive, containerAlive, lockHeld, evidencePtr, sourceRev,
          approvedDigest, gateVerdict, probeBlocked

vars == <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
          workerAlive, containerAlive, lockHeld, evidencePtr, sourceRev,
          approvedDigest, gateVerdict, probeBlocked>>

FreshPassWith(evPtr, rState, rOutcome, rSource, sRev) ==
    /\ evPtr > 0
    /\ rState[evPtr] = "done"
    /\ rOutcome[evPtr] = "PASS"
    /\ (Mutant = "stale_gate" \/ rSource[evPtr] = sRev)

ComputeGate(appDig, evPtr, rState, rOutcome, rSource, sRev) ==
    IF appDig = 0 THEN "REJECTED"
    ELSE IF FreshPassWith(evPtr, rState, rOutcome, rSource, sRev) THEN "READY"
    ELSE "BLOCKED"

Init ==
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
    /\ probeBlocked = FALSE

ClientAccept ==
    /\ approvedDigest = 0
    /\ approvedDigest' = 1
    /\ gateVerdict' = ComputeGate(1, evidencePtr, runState, runOutcome, runSource, sourceRev)
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   workerAlive, containerAlive, lockHeld, evidencePtr, sourceRev, probeBlocked>>

ClientEditSource ==
    /\ sourceRev = 1
    /\ sourceRev' = 2
    /\ gateVerdict' = ComputeGate(approvedDigest, evidencePtr, runState, runOutcome, runSource, 2)
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   workerAlive, containerAlive, lockHeld, evidencePtr, approvedDigest, probeBlocked>>

ClientSubmit(r) ==
    /\ r \in RunIds
    /\ runState[r] = "absent"
    /\ runState' = [runState EXCEPT ![r] = "queued"]
    /\ runSource' = [runSource EXCEPT ![r] = sourceRev]
    /\ cancelReq' = [cancelReq EXCEPT ![r] = FALSE]
    /\ cancelledWhileQueued' = [cancelledWhileQueued EXCEPT ![r] = FALSE]
    /\ UNCHANGED <<runOutcome, workerAlive, containerAlive, lockHeld, evidencePtr,
                   sourceRev, approvedDigest, gateVerdict, probeBlocked>>

ClientCancel(r) ==
    /\ r \in RunIds
    /\ runState[r] \in {"queued", "running"}
    /\ ~cancelReq[r]
    /\ cancelReq' = [cancelReq EXCEPT ![r] = TRUE]
    /\ cancelledWhileQueued' = [cancelledWhileQueued EXCEPT ![r] = (runState[r] = "queued")]
    /\ UNCHANGED <<runState, runSource, runOutcome, workerAlive, containerAlive, lockHeld,
                   evidencePtr, sourceRev, approvedDigest, gateVerdict, probeBlocked>>

ClientRetry(from, to) ==
    /\ from \in RunIds
    /\ to \in RunIds
    /\ from # to
    /\ runState[from] \in {"done", "interrupted"}
    /\ ~workerAlive[from]
    /\ runState[to] = "absent"
    /\ runState' = [runState EXCEPT ![to] = "queued"]
    /\ runSource' = [runSource EXCEPT ![to] = sourceRev]
    /\ runOutcome' = [runOutcome EXCEPT ![to] = "none"]
    /\ cancelReq' = [cancelReq EXCEPT ![to] = FALSE]
    /\ cancelledWhileQueued' = [cancelledWhileQueued EXCEPT ![to] = FALSE]
    /\ UNCHANGED <<workerAlive, containerAlive, lockHeld, evidencePtr,
                   sourceRev, approvedDigest, gateVerdict, probeBlocked>>

WorkerStart(r) ==
    /\ r \in RunIds
    /\ runState[r] = "queued"
    /\ (Mutant = "start_cancelled" \/ ~cancelReq[r])
    /\ runState' = [runState EXCEPT ![r] = "running"]
    /\ workerAlive' = [workerAlive EXCEPT ![r] = TRUE]
    /\ containerAlive' = [containerAlive EXCEPT ![r] = TRUE]
    /\ UNCHANGED <<runSource, runOutcome, cancelReq, cancelledWhileQueued, lockHeld,
                   evidencePtr, sourceRev, approvedDigest, gateVerdict, probeBlocked>>

WorkerComplete(r, res) ==
    /\ r \in RunIds
    /\ runState[r] = "running"
    /\ workerAlive[r]
    /\ res \in {"PASS", "BLOCKED"}
    /\ LET nextState == [runState EXCEPT ![r] = "done"]
           nextOutcome == [runOutcome EXCEPT ![r] = res]
           nextPtr == IF res = "PASS" THEN r ELSE evidencePtr
       IN /\ runState' = nextState
          /\ runOutcome' = nextOutcome
          /\ workerAlive' = [workerAlive EXCEPT ![r] = FALSE]
          /\ containerAlive' = [containerAlive EXCEPT ![r] = FALSE]
          /\ evidencePtr' = nextPtr
          /\ gateVerdict' = ComputeGate(approvedDigest, nextPtr, nextState, nextOutcome, runSource, sourceRev)
    /\ UNCHANGED <<runSource, cancelReq, cancelledWhileQueued, lockHeld,
                   sourceRev, approvedDigest, probeBlocked>>

WorkerCrash(r) ==
    /\ r \in RunIds
    /\ runState[r] = "running"
    /\ workerAlive[r]
    /\ workerAlive' = [workerAlive EXCEPT ![r] = FALSE]
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   containerAlive, lockHeld, evidencePtr, sourceRev, approvedDigest,
                   gateVerdict, probeBlocked>>

WorkerCleanupCrash(r) ==
    /\ r \in RunIds
    /\ runState[r] = "running"
    /\ ~workerAlive[r]
    /\ runState' = [runState EXCEPT ![r] = "interrupted"]
    /\ containerAlive' = [containerAlive EXCEPT ![r] = IF Mutant = "orphan_container" THEN containerAlive[r] ELSE FALSE]
    /\ UNCHANGED <<runSource, runOutcome, cancelReq, cancelledWhileQueued, workerAlive,
                   lockHeld, evidencePtr, sourceRev, approvedDigest, gateVerdict, probeBlocked>>

StoreAcquireLock ==
    /\ ~lockHeld
    /\ lockHeld' = TRUE
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   workerAlive, containerAlive, evidencePtr, sourceRev, approvedDigest,
                   gateVerdict, probeBlocked>>

StoreReleaseLock ==
    /\ lockHeld
    /\ lockHeld' = FALSE
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   workerAlive, containerAlive, evidencePtr, sourceRev, approvedDigest,
                   gateVerdict, probeBlocked>>

ObserverProbe ==
    /\ probeBlocked' = IF Mutant = "blocking_probe" THEN lockHeld ELSE FALSE
    /\ UNCHANGED <<runState, runSource, runOutcome, cancelReq, cancelledWhileQueued,
                   workerAlive, containerAlive, lockHeld, evidencePtr, sourceRev,
                   approvedDigest, gateVerdict>>

Next ==
    \/ ClientAccept
    \/ ClientEditSource
    \/ \E r \in RunIds : ClientSubmit(r)
    \/ \E r \in RunIds : ClientCancel(r)
    \/ \E r1, r2 \in RunIds : ClientRetry(r1, r2)
    \/ \E r \in RunIds : WorkerStart(r)
    \/ \E r \in RunIds : WorkerComplete(r, "PASS")
    \/ \E r \in RunIds : WorkerComplete(r, "BLOCKED")
    \/ \E r \in RunIds : WorkerCrash(r)
    \/ \E r \in RunIds : WorkerCleanupCrash(r)
    \/ StoreAcquireLock
    \/ StoreReleaseLock
    \/ ObserverProbe

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ runState \in [RunIds -> RunStates]
    /\ runSource \in [RunIds -> 0..2]
    /\ runOutcome \in [RunIds -> Outcomes]
    /\ cancelReq \in [RunIds -> BOOLEAN]
    /\ cancelledWhileQueued \in [RunIds -> BOOLEAN]
    /\ workerAlive \in [RunIds -> BOOLEAN]
    /\ containerAlive \in [RunIds -> BOOLEAN]
    /\ lockHeld \in BOOLEAN
    /\ evidencePtr \in 0..2
    /\ sourceRev \in {1, 2}
    /\ approvedDigest \in {0, 1}
    /\ gateVerdict \in Verdicts
    /\ probeBlocked \in BOOLEAN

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

NonBlockingLivenessProbe ==
    ~probeBlocked

====
