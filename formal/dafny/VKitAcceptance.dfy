module VKitAcceptance {
  datatype RunResult =
    | ResNone
    | ResPass
    | ResFail
    | ResBlocked
    | ResOther

  datatype RunState =
    | StateOther
    | StateInterrupted
    | StateDone

  datatype VerdictTag =
    | TagReady
    | TagReadyScoped
    | TagRejected
    | TagFailed
    | TagBlocked
    | TagOther

  datatype DefChangeKind =
    | DefUnchanged
    | DefStrengthening
    | DefWeakening
    | DefIncomparable

  datatype FieldDiff =
    | ListFieldDiff(was: set<string>, current: set<string>)
    | TimeoutFieldDiff(wasPresent: bool, wasVal: real, curPresent: bool, curVal: real)
    | OpaqueFieldDiff

  function RunExitCode(res: RunResult, state: RunState, unfinished: int): int
    ensures res == ResPass ==> RunExitCode(res, state, unfinished) == 0
    ensures res == ResFail ==> RunExitCode(res, state, unfinished) == 1
    ensures res == ResBlocked ==> RunExitCode(res, state, unfinished) == 3
    ensures res == ResOther ==> RunExitCode(res, state, unfinished) == 3
    ensures (res == ResNone && state == StateInterrupted) ==> RunExitCode(res, state, unfinished) == 3
    ensures (res == ResNone && state == StateDone) ==> RunExitCode(res, state, unfinished) == 3
    ensures (res == ResNone && state == StateOther) ==> RunExitCode(res, state, unfinished) == unfinished
  {
    match res
    case ResPass => 0
    case ResFail => 1
    case ResBlocked => 3
    case ResOther => 3
    case ResNone =>
      match state
      case StateInterrupted => 3
      case StateDone => 3
      case StateOther => unfinished
  }

  function VerdictExitCode(tag: VerdictTag): int
    ensures (tag == TagReady || tag == TagReadyScoped) ==> VerdictExitCode(tag) == 0
    ensures (tag == TagRejected || tag == TagFailed) ==> VerdictExitCode(tag) == 1
    ensures (tag == TagBlocked || tag == TagOther) ==> VerdictExitCode(tag) == 3
  {
    match tag
    case TagReady => 0
    case TagReadyScoped => 0
    case TagRejected => 1
    case TagFailed => 1
    case TagBlocked => 3
    case TagOther => 3
  }

  function FieldStronger(d: FieldDiff): bool {
    match d
    case ListFieldDiff(was, current) => !(current <= was)
    case TimeoutFieldDiff(wasPresent, wasVal, curPresent, curVal) =>
      if !wasPresent || !curPresent then true else curVal < wasVal
    case OpaqueFieldDiff => true
  }

  function FieldWeaker(d: FieldDiff): bool {
    match d
    case ListFieldDiff(was, current) => !(was <= current)
    case TimeoutFieldDiff(wasPresent, wasVal, curPresent, curVal) =>
      if !wasPresent || !curPresent then true else curVal > wasVal
    case OpaqueFieldDiff => true
  }

  function AnyStronger(diffs: seq<FieldDiff>): bool
    ensures AnyStronger(diffs) <==> (exists i :: 0 <= i < |diffs| && FieldStronger(diffs[i]))
  {
    if |diffs| == 0 then false
    else FieldStronger(diffs[0]) || AnyStronger(diffs[1..])
  }

  function AnyWeaker(diffs: seq<FieldDiff>): bool
    ensures AnyWeaker(diffs) <==> (exists i :: 0 <= i < |diffs| && FieldWeaker(diffs[i]))
  {
    if |diffs| == 0 then false
    else FieldWeaker(diffs[0]) || AnyWeaker(diffs[1..])
  }

  function DefChange(hasOldDict: bool, diffs: seq<FieldDiff>): DefChangeKind
    ensures !hasOldDict ==> DefChange(hasOldDict, diffs) == DefIncomparable
    ensures (hasOldDict && |diffs| == 0) ==> DefChange(hasOldDict, diffs) == DefUnchanged
    ensures DefChange(hasOldDict, diffs) == DefStrengthening ==>
      (hasOldDict && |diffs| > 0 && AnyStronger(diffs) && !AnyWeaker(diffs))
    ensures DefChange(hasOldDict, diffs) == DefWeakening ==>
      (hasOldDict && |diffs| > 0 && AnyWeaker(diffs) && !AnyStronger(diffs))
    ensures (hasOldDict && |diffs| > 0 && AnyStronger(diffs) && AnyWeaker(diffs)) ==>
      DefChange(hasOldDict, diffs) == DefIncomparable
  {
    if !hasOldDict then
      DefIncomparable
    else if |diffs| == 0 then
      DefUnchanged
    else
      var s := AnyStronger(diffs);
      var w := AnyWeaker(diffs);
      if s && !w then DefStrengthening
      else if w && !s then DefWeakening
      else DefIncomparable
  }
}
