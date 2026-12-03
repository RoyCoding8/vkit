module VKitGate {
  datatype Freshness =
    | FreshPass
    | FreshFail
    | FreshBlocked
    | Stale
    | Missing
    | NotApproved
    | Blocked

  datatype Verdict =
    | Ready
    | ReadyScoped
    | Rejected
    | GateBlocked

  datatype GateReason =
    | ReasonWeakenedCheck
    | ReasonIncomparable
    | ReasonNoChecks
    | ReasonMissingInventory
    | ReasonObligationRemoved
    | ReasonFreshFail
    | ReasonNotApproved
    | ReasonUncoveredChange
    | ReasonReady
    | ReasonFreshBlocked
    | ReasonBlocked
    | ReasonStale
    | ReasonMissing

  datatype GateDecision = GateDecision(verdict: Verdict, reason: GateReason)

  function VerdictSeverity(v: Verdict): nat {
    match v
    case Ready => 0
    case ReadyScoped => 1
    case GateBlocked => 2
    case Rejected => 3
  }

  lemma VerdictPrecedenceOrder()
    ensures VerdictSeverity(Rejected) > VerdictSeverity(GateBlocked)
    ensures VerdictSeverity(GateBlocked) > VerdictSeverity(ReadyScoped)
    ensures VerdictSeverity(ReadyScoped) > VerdictSeverity(Ready)
  {}

  function HasFreshness(items: seq<Freshness>, target: Freshness): bool
    ensures HasFreshness(items, target) <==> (exists i :: 0 <= i < |items| && items[i] == target)
  {
    if |items| == 0 then false
    else items[0] == target || HasFreshness(items[1..], target)
  }

  function AllFreshPass(items: seq<Freshness>): bool
    ensures AllFreshPass(items) <==> (forall i :: 0 <= i < |items| ==> items[i] == FreshPass)
  {
    if |items| == 0 then true
    else items[0] == FreshPass && AllFreshPass(items[1..])
  }

  lemma AllFreshPassConcat(a: seq<Freshness>, b: seq<Freshness>)
    ensures AllFreshPass(a + b) <==> (AllFreshPass(a) && AllFreshPass(b))
  {
    if |a| == 0 {
      assert a + b == b;
    } else {
      assert (a + b)[0] == a[0];
      assert (a + b)[1..] == a[1..] + b;
      AllFreshPassConcat(a[1..], b);
    }
  }

  function FirstBlockedReason(items: seq<Freshness>): GateReason
    requires !AllFreshPass(items)
    requires !HasFreshness(items, FreshFail)
    requires !HasFreshness(items, NotApproved)
    ensures FirstBlockedReason(items) == ReasonFreshBlocked ||
            FirstBlockedReason(items) == ReasonBlocked ||
            FirstBlockedReason(items) == ReasonStale ||
            FirstBlockedReason(items) == ReasonMissing
  {
    if HasFreshness(items, FreshBlocked) then ReasonFreshBlocked
    else if HasFreshness(items, Blocked) then ReasonBlocked
    else if HasFreshness(items, Stale) then ReasonStale
    else ReasonMissing
  }

  function DecideGate(
    checks: seq<Freshness>,
    requiredFormal: seq<Freshness>,
    hasInventory: bool,
    hasGhosts: bool,
    hasWeakened: bool,
    hasIncomparable: bool,
    hasUncovered: bool
  ): GateDecision
    ensures hasWeakened ==>
      DecideGate(checks, requiredFormal, hasInventory, hasGhosts, hasWeakened, hasIncomparable, hasUncovered)
        == GateDecision(Rejected, ReasonWeakenedCheck)
    ensures !hasWeakened && hasIncomparable ==>
      DecideGate(checks, requiredFormal, hasInventory, hasGhosts, hasWeakened, hasIncomparable, hasUncovered)
        == GateDecision(GateBlocked, ReasonIncomparable)
    ensures
      (HasFreshness(checks + requiredFormal, FreshFail) ||
       HasFreshness(checks + requiredFormal, NotApproved) ||
       hasWeakened ||
       hasGhosts ||
       (!hasInventory && (|checks| > 0 || |requiredFormal| > 0)))
      ==>
      (DecideGate(checks, requiredFormal, hasInventory, hasGhosts, hasWeakened, hasIncomparable, hasUncovered).verdict != Ready &&
       DecideGate(checks, requiredFormal, hasInventory, hasGhosts, hasWeakened, hasIncomparable, hasUncovered).verdict != ReadyScoped)
    ensures
      (DecideGate(checks, requiredFormal, hasInventory, hasGhosts, hasWeakened, hasIncomparable, hasUncovered).verdict == Ready ||
       DecideGate(checks, requiredFormal, hasInventory, hasGhosts, hasWeakened, hasIncomparable, hasUncovered).verdict == ReadyScoped)
      ==>
      (!hasWeakened && !hasIncomparable && hasInventory && !hasGhosts &&
       (|checks| > 0 || |requiredFormal| > 0) &&
       AllFreshPass(checks) && AllFreshPass(requiredFormal))
    ensures
      DecideGate(checks, requiredFormal, hasInventory, hasGhosts, hasWeakened, hasIncomparable, hasUncovered).verdict == Ready
      ==> !hasUncovered
    ensures
      DecideGate(checks, requiredFormal, hasInventory, hasGhosts, hasWeakened, hasIncomparable, hasUncovered).verdict == ReadyScoped
      ==> hasUncovered
  {
    AllFreshPassConcat(checks, requiredFormal);
    var combined := checks + requiredFormal;
    if hasWeakened then
      GateDecision(Rejected, ReasonWeakenedCheck)
    else if hasIncomparable then
      GateDecision(GateBlocked, ReasonIncomparable)
    else if |checks| == 0 && |requiredFormal| == 0 && !hasGhosts then
      GateDecision(GateBlocked, ReasonNoChecks)
    else if !hasInventory && (|checks| > 0 || |requiredFormal| > 0) then
      GateDecision(Rejected, ReasonMissingInventory)
    else if hasGhosts then
      GateDecision(Rejected, ReasonObligationRemoved)
    else if HasFreshness(combined, FreshFail) then
      GateDecision(Rejected, ReasonFreshFail)
    else if HasFreshness(combined, NotApproved) then
      GateDecision(Rejected, ReasonNotApproved)
    else if AllFreshPass(combined) then
      if hasUncovered then
        GateDecision(ReadyScoped, ReasonUncoveredChange)
      else
        GateDecision(Ready, ReasonReady)
    else
      GateDecision(GateBlocked, FirstBlockedReason(combined))
  }
}
