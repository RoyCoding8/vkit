---- MODULE VKitProtocol_TTrace_1796264199 ----
EXTENDS Sequences, TLCExt, Toolbox, Naturals, TLC, VKitProtocol

_expression ==
    LET VKitProtocol_TEExpression == INSTANCE VKitProtocol_TEExpression
    IN VKitProtocol_TEExpression!expression
----

_trace ==
    LET VKitProtocol_TETrace == INSTANCE VKitProtocol_TETrace
    IN VKitProtocol_TETrace!trace
----

_inv ==
    ~(
        TLCGet("level") = Len(_TETrace)
        /\
        cancelReq = (<<FALSE, FALSE>>)
        /\
        runSource = (<<1, 0>>)
        /\
        cancelledWhileQueued = (<<FALSE, FALSE>>)
        /\
        sessionStarted = (FALSE)
        /\
        runOutcome = (<<"PASS", "none">>)
        /\
        lockHeld = (FALSE)
        /\
        sourceRev = (2)
        /\
        workerAlive = (<<FALSE, FALSE>>)
        /\
        approvedDigest = (1)
        /\
        bypassLogged = (FALSE)
        /\
        gateVerdict = ("READY")
        /\
        containerAlive = (<<FALSE, FALSE>>)
        /\
        runState = (<<"done", "absent">>)
        /\
        lastDecision = ("none")
        /\
        lastBypass = (FALSE)
        /\
        evidencePtr = (1)
    )
----

_init ==
    /\ sourceRev = _TETrace[1].sourceRev
    /\ cancelledWhileQueued = _TETrace[1].cancelledWhileQueued
    /\ lastDecision = _TETrace[1].lastDecision
    /\ lastBypass = _TETrace[1].lastBypass
    /\ cancelReq = _TETrace[1].cancelReq
    /\ sessionStarted = _TETrace[1].sessionStarted
    /\ containerAlive = _TETrace[1].containerAlive
    /\ runOutcome = _TETrace[1].runOutcome
    /\ lockHeld = _TETrace[1].lockHeld
    /\ bypassLogged = _TETrace[1].bypassLogged
    /\ runState = _TETrace[1].runState
    /\ workerAlive = _TETrace[1].workerAlive
    /\ approvedDigest = _TETrace[1].approvedDigest
    /\ evidencePtr = _TETrace[1].evidencePtr
    /\ runSource = _TETrace[1].runSource
    /\ gateVerdict = _TETrace[1].gateVerdict
----

_next ==
    /\ \E i,j \in DOMAIN _TETrace:
        /\ \/ /\ j = i + 1
              /\ i = TLCGet("level")
        /\ sourceRev  = _TETrace[i].sourceRev
        /\ sourceRev' = _TETrace[j].sourceRev
        /\ cancelledWhileQueued  = _TETrace[i].cancelledWhileQueued
        /\ cancelledWhileQueued' = _TETrace[j].cancelledWhileQueued
        /\ lastDecision  = _TETrace[i].lastDecision
        /\ lastDecision' = _TETrace[j].lastDecision
        /\ lastBypass  = _TETrace[i].lastBypass
        /\ lastBypass' = _TETrace[j].lastBypass
        /\ cancelReq  = _TETrace[i].cancelReq
        /\ cancelReq' = _TETrace[j].cancelReq
        /\ sessionStarted  = _TETrace[i].sessionStarted
        /\ sessionStarted' = _TETrace[j].sessionStarted
        /\ containerAlive  = _TETrace[i].containerAlive
        /\ containerAlive' = _TETrace[j].containerAlive
        /\ runOutcome  = _TETrace[i].runOutcome
        /\ runOutcome' = _TETrace[j].runOutcome
        /\ lockHeld  = _TETrace[i].lockHeld
        /\ lockHeld' = _TETrace[j].lockHeld
        /\ bypassLogged  = _TETrace[i].bypassLogged
        /\ bypassLogged' = _TETrace[j].bypassLogged
        /\ runState  = _TETrace[i].runState
        /\ runState' = _TETrace[j].runState
        /\ workerAlive  = _TETrace[i].workerAlive
        /\ workerAlive' = _TETrace[j].workerAlive
        /\ approvedDigest  = _TETrace[i].approvedDigest
        /\ approvedDigest' = _TETrace[j].approvedDigest
        /\ evidencePtr  = _TETrace[i].evidencePtr
        /\ evidencePtr' = _TETrace[j].evidencePtr
        /\ runSource  = _TETrace[i].runSource
        /\ runSource' = _TETrace[j].runSource
        /\ gateVerdict  = _TETrace[i].gateVerdict
        /\ gateVerdict' = _TETrace[j].gateVerdict

\* Uncomment the ASSUME below to write the states of the error trace
\* to the given file in Json format. Note that you can pass any tuple
\* to `JsonSerialize`. For example, a sub-sequence of _TETrace.
    \* ASSUME
    \*     LET J == INSTANCE Json
    \*         IN J!JsonSerialize("VKitProtocol_TTrace_1796264199.json", _TETrace)

=============================================================================

 Note that you can extract this module `VKitProtocol_TEExpression`
  to a dedicated file to reuse `expression` (the module in the 
  dedicated `VKitProtocol_TEExpression.tla` file takes precedence 
  over the module `VKitProtocol_TEExpression` below).

---- MODULE VKitProtocol_TEExpression ----
EXTENDS Sequences, TLCExt, Toolbox, Naturals, TLC, VKitProtocol

expression == 
    [
        \* To hide variables of the `VKitProtocol` spec from the error trace,
        \* remove the variables below.  The trace will be written in the order
        \* of the fields of this record.
        sourceRev |-> sourceRev
        ,cancelledWhileQueued |-> cancelledWhileQueued
        ,lastDecision |-> lastDecision
        ,lastBypass |-> lastBypass
        ,cancelReq |-> cancelReq
        ,sessionStarted |-> sessionStarted
        ,containerAlive |-> containerAlive
        ,runOutcome |-> runOutcome
        ,lockHeld |-> lockHeld
        ,bypassLogged |-> bypassLogged
        ,runState |-> runState
        ,workerAlive |-> workerAlive
        ,approvedDigest |-> approvedDigest
        ,evidencePtr |-> evidencePtr
        ,runSource |-> runSource
        ,gateVerdict |-> gateVerdict
        
        \* Put additional constant-, state-, and action-level expressions here:
        \* ,_stateNumber |-> _TEPosition
        \* ,_sourceRevUnchanged |-> sourceRev = sourceRev'
        
        \* Format the `sourceRev` variable as Json value.
        \* ,_sourceRevJson |->
        \*     LET J == INSTANCE Json
        \*     IN J!ToJson(sourceRev)
        
        \* Lastly, you may build expressions over arbitrary sets of states by
        \* leveraging the _TETrace operator.  For example, this is how to
        \* count the number of times a spec variable changed up to the current
        \* state in the trace.
        \* ,_sourceRevModCount |->
        \*     LET F[s \in DOMAIN _TETrace] ==
        \*         IF s = 1 THEN 0
        \*         ELSE IF _TETrace[s].sourceRev # _TETrace[s-1].sourceRev
        \*             THEN 1 + F[s-1] ELSE F[s-1]
        \*     IN F[_TEPosition - 1]
    ]

=============================================================================



Parsing and semantic processing can take forever if the trace below is long.
 In this case, it is advised to uncomment the module below to deserialize the
 trace from a generated binary file.

\*
\*---- MODULE VKitProtocol_TETrace ----
\*EXTENDS IOUtils, TLC, VKitProtocol
\*
\*trace == IODeserialize("VKitProtocol_TTrace_1796264199.bin", TRUE)
\*
\*=============================================================================
\*

---- MODULE VKitProtocol_TETrace ----
EXTENDS TLC, VKitProtocol

trace == 
    <<
    ([cancelReq |-> <<FALSE, FALSE>>,runSource |-> <<0, 0>>,cancelledWhileQueued |-> <<FALSE, FALSE>>,sessionStarted |-> FALSE,runOutcome |-> <<"none", "none">>,lockHeld |-> FALSE,sourceRev |-> 1,workerAlive |-> <<FALSE, FALSE>>,approvedDigest |-> 0,bypassLogged |-> FALSE,gateVerdict |-> "REJECTED",containerAlive |-> <<FALSE, FALSE>>,runState |-> <<"absent", "absent">>,lastDecision |-> "none",lastBypass |-> FALSE,evidencePtr |-> 0]),
    ([cancelReq |-> <<FALSE, FALSE>>,runSource |-> <<0, 0>>,cancelledWhileQueued |-> <<FALSE, FALSE>>,sessionStarted |-> FALSE,runOutcome |-> <<"none", "none">>,lockHeld |-> FALSE,sourceRev |-> 1,workerAlive |-> <<FALSE, FALSE>>,approvedDigest |-> 1,bypassLogged |-> FALSE,gateVerdict |-> "BLOCKED",containerAlive |-> <<FALSE, FALSE>>,runState |-> <<"absent", "absent">>,lastDecision |-> "none",lastBypass |-> FALSE,evidencePtr |-> 0]),
    ([cancelReq |-> <<FALSE, FALSE>>,runSource |-> <<1, 0>>,cancelledWhileQueued |-> <<FALSE, FALSE>>,sessionStarted |-> FALSE,runOutcome |-> <<"none", "none">>,lockHeld |-> FALSE,sourceRev |-> 1,workerAlive |-> <<FALSE, FALSE>>,approvedDigest |-> 1,bypassLogged |-> FALSE,gateVerdict |-> "BLOCKED",containerAlive |-> <<FALSE, FALSE>>,runState |-> <<"queued", "absent">>,lastDecision |-> "none",lastBypass |-> FALSE,evidencePtr |-> 0]),
    ([cancelReq |-> <<FALSE, FALSE>>,runSource |-> <<1, 0>>,cancelledWhileQueued |-> <<FALSE, FALSE>>,sessionStarted |-> FALSE,runOutcome |-> <<"none", "none">>,lockHeld |-> FALSE,sourceRev |-> 2,workerAlive |-> <<FALSE, FALSE>>,approvedDigest |-> 1,bypassLogged |-> FALSE,gateVerdict |-> "BLOCKED",containerAlive |-> <<FALSE, FALSE>>,runState |-> <<"queued", "absent">>,lastDecision |-> "none",lastBypass |-> FALSE,evidencePtr |-> 0]),
    ([cancelReq |-> <<FALSE, FALSE>>,runSource |-> <<1, 0>>,cancelledWhileQueued |-> <<FALSE, FALSE>>,sessionStarted |-> FALSE,runOutcome |-> <<"none", "none">>,lockHeld |-> FALSE,sourceRev |-> 2,workerAlive |-> <<TRUE, FALSE>>,approvedDigest |-> 1,bypassLogged |-> FALSE,gateVerdict |-> "BLOCKED",containerAlive |-> <<TRUE, FALSE>>,runState |-> <<"running", "absent">>,lastDecision |-> "none",lastBypass |-> FALSE,evidencePtr |-> 0]),
    ([cancelReq |-> <<FALSE, FALSE>>,runSource |-> <<1, 0>>,cancelledWhileQueued |-> <<FALSE, FALSE>>,sessionStarted |-> FALSE,runOutcome |-> <<"PASS", "none">>,lockHeld |-> FALSE,sourceRev |-> 2,workerAlive |-> <<FALSE, FALSE>>,approvedDigest |-> 1,bypassLogged |-> FALSE,gateVerdict |-> "READY",containerAlive |-> <<FALSE, FALSE>>,runState |-> <<"done", "absent">>,lastDecision |-> "none",lastBypass |-> FALSE,evidencePtr |-> 1])
    >>
----


=============================================================================

---- CONFIG VKitProtocol_TTrace_1796264199 ----
CONSTANTS
    Mutant = "stale_gate"

INVARIANT
    _inv

CHECK_DEADLOCK
    \* CHECK_DEADLOCK off because of PROPERTY or INVARIANT above.
    FALSE

INIT
    _init

NEXT
    _next

CONSTANT
    _TETrace <- _trace

ALIAS
    _expression
=============================================================================
\* Generated on Thu Dec 03 02:16:40 UTC 2026