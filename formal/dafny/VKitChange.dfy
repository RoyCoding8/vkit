module VKitChange {
  datatype Option<T> = None | Some(val: T)

  datatype Contract = Contract(
    domainDigest: string,
    admissibleInputs: seq<string>,
    allowedOutputs: map<string, seq<string>>
  )

  datatype RefinementResult = RefinementResult(
    preconditionIncluded: bool,
    postconditionIncluded: bool,
    inputWitness: Option<string>,
    outputWitness: Option<(string, string)>
  )

  datatype ComparisonKind =
    | CompEquivalent
    | CompStrengthens
    | CompWeakens
    | CompIncomparable
    | CompVacuous
    | CompUnknown

  datatype ComparisonResult = ComparisonResult(
    kind: ComparisonKind,
    oldToNew: Option<RefinementResult>,
    newToOld: Option<RefinementResult>
  )

  datatype EntailmentKind =
    | EntEntailed
    | EntNotEntailed
    | EntVacuous
    | EntUnknown

  datatype EntailmentResult = EntailmentResult(
    kind: EntailmentKind,
    inputsIncluded: Option<bool>,
    outputsIncluded: Option<bool>,
    inputWitness: Option<string>,
    outputWitness: Option<(string, string)>
  )

  datatype DelegationError =
    | ErrDifferentIntent
    | ErrDifferentDomains
    | ErrEmptyLegalInputs
    | ErrDifferentLegalInputs
    | ErrEmptyIntersection
    | ErrNotEntailed
    | ErrNotStrictStrengthening
    | ErrMissingStrictnessWitness
    | ErrNearMissInputIllegal
    | ErrNearMissOutputOutsideDomain
    | ErrNearMissOutputNotInBaseline
    | ErrNearMissOutputInIntent
    | ErrNearMissOutputInClaim

  datatype DelegationVerdict =
    | DelegationAccepted(strictnessInput: string, strictnessOutput: string)
    | DelegationRejected(error: DelegationError, detailInput: string, detailOutput: string)

  datatype DifferenceKind =
    | DiffPreserved
    | DiffGuardedRequirementMet
    | DiffStandingIntentRepair
    | DiffViolation
    | DiffUnknown

  datatype DifferenceStatus =
    | StatusObservedConformance
    | StatusObservedViolation
    | StatusUnknown

  datatype ChangeMethodStatus =
    | MethodObservedViolation
    | MethodProofRejected
    | MethodObservedConformance
    | MethodVerified
    | MethodUnknown
    | MethodOther

  datatype ChangeConclusion =
    | ConclObservedViolation
    | ConclProofRejected
    | ConclUnsupported
    | ConclUnknown
    | ConclModelVerified
    | ConclObservedConformance

  function SeqToSet(xs: seq<string>): set<string>
    ensures forall s :: s in SeqToSet(xs) <==> s in xs
  {
    set i | 0 <= i < |xs| :: xs[i]
  }

  function OutputsSeq(c: Contract, token: string): seq<string> {
    if token in c.allowedOutputs then c.allowedOutputs[token] else []
  }

  function OutputsSet(c: Contract, token: string): set<string>
    ensures forall o :: o in OutputsSet(c, token) <==> o in OutputsSeq(c, token)
  {
    SeqToSet(OutputsSeq(c, token))
  }

  function FirstMissingInput(inputs: seq<string>, target: set<string>): Option<string>
    ensures FirstMissingInput(inputs, target).None? <==> (forall i :: 0 <= i < |inputs| ==> inputs[i] in target)
    ensures FirstMissingInput(inputs, target).Some? ==>
      (FirstMissingInput(inputs, target).val in inputs && !(FirstMissingInput(inputs, target).val in target))
  {
    if |inputs| == 0 then None
    else if !(inputs[0] in target) then Some(inputs[0])
    else FirstMissingInput(inputs[1..], target)
  }

  function FirstExtraOutput(outs: seq<string>, allowed: set<string>): Option<string>
    ensures FirstExtraOutput(outs, allowed).None? <==> (forall i :: 0 <= i < |outs| ==> outs[i] in allowed)
    ensures FirstExtraOutput(outs, allowed).Some? ==>
      (FirstExtraOutput(outs, allowed).val in outs && !(FirstExtraOutput(outs, allowed).val in allowed))
  {
    if |outs| == 0 then None
    else if !(outs[0] in allowed) then Some(outs[0])
    else FirstExtraOutput(outs[1..], allowed)
  }

  function FirstPostWitness(inputs: seq<string>, oldC: Contract, newC: Contract): Option<(string, string)>
    ensures FirstPostWitness(inputs, oldC, newC).None? <==>
      (forall i :: 0 <= i < |inputs| ==> OutputsSet(newC, inputs[i]) <= OutputsSet(oldC, inputs[i]))
  {
    if |inputs| == 0 then None
    else
      var token := inputs[0];
      var extra := FirstExtraOutput(OutputsSeq(newC, token), OutputsSet(oldC, token));
      if extra.Some? then Some((token, extra.val))
      else FirstPostWitness(inputs[1..], oldC, newC)
  }

  function Refines(oldC: Contract, newC: Contract): RefinementResult
    ensures Refines(oldC, newC).preconditionIncluded <==>
      (SeqToSet(oldC.admissibleInputs) <= SeqToSet(newC.admissibleInputs))
    ensures Refines(oldC, newC).postconditionIncluded <==>
      (forall i :: 0 <= i < |oldC.admissibleInputs| ==>
        OutputsSet(newC, oldC.admissibleInputs[i]) <= OutputsSet(oldC, oldC.admissibleInputs[i]))
  {
    var inW := FirstMissingInput(oldC.admissibleInputs, SeqToSet(newC.admissibleInputs));
    var outW := FirstPostWitness(oldC.admissibleInputs, oldC, newC);
    RefinementResult(inW.None?, outW.None?, inW, outW)
  }

  function RefinesHolds(r: RefinementResult): bool {
    r.preconditionIncluded && r.postconditionIncluded
  }

  function CompareContracts(oldC: Contract, newC: Contract): ComparisonResult
    ensures oldC.domainDigest != newC.domainDigest ==>
      CompareContracts(oldC, newC) == ComparisonResult(CompUnknown, None, None)
    ensures (oldC.domainDigest == newC.domainDigest && (|oldC.admissibleInputs| == 0 || |newC.admissibleInputs| == 0)) ==>
      CompareContracts(oldC, newC).kind == CompVacuous
    ensures CompareContracts(oldC, newC).kind == CompStrengthens ==>
      (oldC.domainDigest == newC.domainDigest && |oldC.admissibleInputs| > 0 && |newC.admissibleInputs| > 0 &&
       RefinesHolds(Refines(oldC, newC)) && !RefinesHolds(Refines(newC, oldC)))
    ensures CompareContracts(oldC, newC).kind == CompEquivalent ==>
      (oldC.domainDigest == newC.domainDigest && |oldC.admissibleInputs| > 0 && |newC.admissibleInputs| > 0 &&
       RefinesHolds(Refines(oldC, newC)) && RefinesHolds(Refines(newC, oldC)))
  {
    if oldC.domainDigest != newC.domainDigest then
      ComparisonResult(CompUnknown, None, None)
    else
      var o2n := Refines(oldC, newC);
      var n2o := Refines(newC, oldC);
      var kind :=
        if |oldC.admissibleInputs| == 0 || |newC.admissibleInputs| == 0 then CompVacuous
        else if RefinesHolds(o2n) && RefinesHolds(n2o) then CompEquivalent
        else if RefinesHolds(o2n) then CompStrengthens
        else if RefinesHolds(n2o) then CompWeakens
        else CompIncomparable;
      ComparisonResult(kind, Some(o2n), Some(n2o))
  }

  function FirstEntailmentOutputWitness(
    inputs: seq<string>,
    claimInputs: set<string>,
    intentC: Contract,
    claimC: Contract
  ): Option<(string, string)>
    ensures FirstEntailmentOutputWitness(inputs, claimInputs, intentC, claimC).None? <==>
      (forall i :: 0 <= i < |inputs| && inputs[i] in claimInputs ==>
        OutputsSet(intentC, inputs[i]) <= OutputsSet(claimC, inputs[i]))
  {
    if |inputs| == 0 then None
    else
      var token := inputs[0];
      if token in claimInputs then
        var extra := FirstExtraOutput(OutputsSeq(intentC, token), OutputsSet(claimC, token));
        if extra.Some? then Some((token, extra.val))
        else FirstEntailmentOutputWitness(inputs[1..], claimInputs, intentC, claimC)
      else
        FirstEntailmentOutputWitness(inputs[1..], claimInputs, intentC, claimC)
  }

  function IntentEntailsClaim(intentC: Contract, claimC: Contract): EntailmentResult
    ensures intentC.domainDigest != claimC.domainDigest ==>
      IntentEntailsClaim(intentC, claimC) == EntailmentResult(EntUnknown, None, None, None, None)
    ensures IntentEntailsClaim(intentC, claimC).kind == EntEntailed ==>
      (intentC.domainDigest == claimC.domainDigest &&
       |intentC.admissibleInputs| > 0 &&
       SeqToSet(intentC.admissibleInputs) <= SeqToSet(claimC.admissibleInputs) &&
       (forall i :: 0 <= i < |intentC.admissibleInputs| ==>
         OutputsSet(intentC, intentC.admissibleInputs[i]) <= OutputsSet(claimC, intentC.admissibleInputs[i])))
  {
    if intentC.domainDigest != claimC.domainDigest then
      EntailmentResult(EntUnknown, None, None, None, None)
    else
      var claimSet := SeqToSet(claimC.admissibleInputs);
      var inW := FirstMissingInput(intentC.admissibleInputs, claimSet);
      var outW := FirstEntailmentOutputWitness(intentC.admissibleInputs, claimSet, intentC, claimC);
      var inOk := inW.None?;
      var outOk := outW.None?;
      var kind :=
        if |intentC.admissibleInputs| == 0 then EntVacuous
        else if inOk && outOk then EntEntailed
        else EntNotEntailed;
      EntailmentResult(kind, Some(inOk), Some(outOk), inW, outW)
  }

  function FilterInSet(xs: seq<string>, allowed: set<string>): seq<string>
    ensures forall s :: s in FilterInSet(xs, allowed) <==> (s in xs && s in allowed)
  {
    if |xs| == 0 then []
    else if xs[0] in allowed then [xs[0]] + FilterInSet(xs[1..], allowed)
    else FilterInSet(xs[1..], allowed)
  }

  function FirstEmptyIntersection(
    inputs: seq<string>,
    intentC: Contract,
    assumptionsC: Contract
  ): Option<string>
    ensures FirstEmptyIntersection(inputs, intentC, assumptionsC).None? <==>
      (forall i :: 0 <= i < |inputs| ==>
        |FilterInSet(OutputsSeq(intentC, inputs[i]), OutputsSet(assumptionsC, inputs[i]))| > 0)
  {
    if |inputs| == 0 then None
    else
      var token := inputs[0];
      var inter := FilterInSet(OutputsSeq(intentC, token), OutputsSet(assumptionsC, token));
      if |inter| == 0 then Some(token)
      else FirstEmptyIntersection(inputs[1..], intentC, assumptionsC)
  }

  function BuildConstrainedOutputs(
    inputs: seq<string>,
    intentC: Contract,
    assumptionsC: Contract
  ): map<string, seq<string>>
    ensures forall k :: k in BuildConstrainedOutputs(inputs, intentC, assumptionsC) <==> k in inputs
    ensures forall i :: 0 <= i < |inputs| ==>
      BuildConstrainedOutputs(inputs, intentC, assumptionsC)[inputs[i]] ==
        FilterInSet(OutputsSeq(intentC, inputs[i]), OutputsSet(assumptionsC, inputs[i]))
  {
    map i | 0 <= i < |inputs| ::
      inputs[i] := FilterInSet(OutputsSeq(intentC, inputs[i]), OutputsSet(assumptionsC, inputs[i]))
  }

  function CheckDelegation(
    intentDigest: string,
    basisIntentDigest: string,
    intentC: Contract,
    baselineC: Contract,
    assumptionsC: Contract,
    claimC: Contract,
    domainObservations: set<string>,
    nearMissInput: string,
    nearMissOutput: string
  ): DelegationVerdict
    ensures (CheckDelegation(
      intentDigest, basisIntentDigest, intentC, baselineC, assumptionsC, claimC,
      domainObservations, nearMissInput, nearMissOutput
    ).DelegationAccepted?) ==> (
      basisIntentDigest == intentDigest &&
      baselineC.domainDigest == intentC.domainDigest &&
      assumptionsC.domainDigest == intentC.domainDigest &&
      claimC.domainDigest == intentC.domainDigest &&
      |intentC.admissibleInputs| > 0 &&
      SeqToSet(baselineC.admissibleInputs) == SeqToSet(intentC.admissibleInputs) &&
      SeqToSet(assumptionsC.admissibleInputs) == SeqToSet(intentC.admissibleInputs) &&
      SeqToSet(claimC.admissibleInputs) == SeqToSet(intentC.admissibleInputs) &&
      FirstEmptyIntersection(intentC.admissibleInputs, intentC, assumptionsC).None? &&
      CompareContracts(baselineC, claimC).kind == CompStrengthens &&
      nearMissInput in SeqToSet(intentC.admissibleInputs) &&
      nearMissOutput in domainObservations &&
      nearMissOutput in OutputsSet(baselineC, nearMissInput) &&
      !(nearMissOutput in OutputsSet(intentC, nearMissInput)) &&
      !(nearMissOutput in OutputsSet(claimC, nearMissInput))
    )
  {
    if basisIntentDigest != intentDigest then
      DelegationRejected(ErrDifferentIntent, "", "")
    else if baselineC.domainDigest != intentC.domainDigest ||
            assumptionsC.domainDigest != intentC.domainDigest ||
            claimC.domainDigest != intentC.domainDigest then
      DelegationRejected(ErrDifferentDomains, "", "")
    else if |intentC.admissibleInputs| == 0 then
      DelegationRejected(ErrEmptyLegalInputs, "", "")
    else
      var legalInputs := SeqToSet(intentC.admissibleInputs);
      if SeqToSet(baselineC.admissibleInputs) != legalInputs ||
         SeqToSet(assumptionsC.admissibleInputs) != legalInputs ||
         SeqToSet(claimC.admissibleInputs) != legalInputs then
        DelegationRejected(ErrDifferentLegalInputs, "", "")
      else
        var emptyInter := FirstEmptyIntersection(intentC.admissibleInputs, intentC, assumptionsC);
        if emptyInter.Some? then
          DelegationRejected(ErrEmptyIntersection, emptyInter.val, "")
        else
          var constrained := Contract(
            intentC.domainDigest,
            intentC.admissibleInputs,
            BuildConstrainedOutputs(intentC.admissibleInputs, intentC, assumptionsC)
          );
          var entailment := IntentEntailsClaim(constrained, claimC);
          if entailment.kind != EntEntailed then
            match entailment.outputWitness
            case Some(pair) => DelegationRejected(ErrNotEntailed, pair.0, pair.1)
            case None => DelegationRejected(ErrNotEntailed, "", "")
          else
            var cmp := CompareContracts(baselineC, claimC);
            if cmp.kind != CompStrengthens then
              DelegationRejected(ErrNotStrictStrengthening, "", "")
            else
              match cmp.newToOld
              case None => DelegationRejected(ErrMissingStrictnessWitness, "", "")
              case Some(n2o) =>
                match n2o.outputWitness
                case None => DelegationRejected(ErrMissingStrictnessWitness, "", "")
                case Some(w) =>
                  if !(nearMissInput in legalInputs) then
                    DelegationRejected(ErrNearMissInputIllegal, "", "")
                  else if !(nearMissOutput in domainObservations) then
                    DelegationRejected(ErrNearMissOutputOutsideDomain, "", "")
                  else if !(nearMissOutput in OutputsSet(baselineC, nearMissInput)) then
                    DelegationRejected(ErrNearMissOutputNotInBaseline, "", "")
                  else if nearMissOutput in OutputsSet(intentC, nearMissInput) then
                    DelegationRejected(ErrNearMissOutputInIntent, "", "")
                  else if nearMissOutput in OutputsSet(claimC, nearMissInput) then
                    DelegationRejected(ErrNearMissOutputInClaim, "", "")
                  else
                    DelegationAccepted(w.0, w.1)
  }

  function ClassifyDifference(
    baseOutput: string,
    candidateOutput: string,
    standingOutputs: set<string>,
    hasGuards: bool,
    guardIntersection: set<string>
  ): DifferenceKind
    ensures !(candidateOutput in standingOutputs) ==>
      ClassifyDifference(baseOutput, candidateOutput, standingOutputs, hasGuards, guardIntersection) == DiffViolation
    ensures (candidateOutput in standingOutputs && hasGuards && !(candidateOutput in guardIntersection)) ==>
      ClassifyDifference(baseOutput, candidateOutput, standingOutputs, hasGuards, guardIntersection) == DiffViolation
    ensures (candidateOutput in standingOutputs && hasGuards && candidateOutput in guardIntersection) ==>
      ClassifyDifference(baseOutput, candidateOutput, standingOutputs, hasGuards, guardIntersection) == DiffGuardedRequirementMet
    ensures (candidateOutput in standingOutputs && !hasGuards && baseOutput == candidateOutput) ==>
      ClassifyDifference(baseOutput, candidateOutput, standingOutputs, hasGuards, guardIntersection) == DiffPreserved
  {
    if !(candidateOutput in standingOutputs) then
      DiffViolation
    else if hasGuards then
      if !(candidateOutput in guardIntersection) then DiffViolation
      else DiffGuardedRequirementMet
    else if baseOutput == candidateOutput then
      DiffPreserved
    else if !(baseOutput in standingOutputs) then
      DiffStandingIntentRepair
    else
      DiffViolation
  }

  function HasDiffKind(kinds: seq<DifferenceKind>, target: DifferenceKind): bool
    ensures HasDiffKind(kinds, target) <==> (exists i :: 0 <= i < |kinds| && kinds[i] == target)
  {
    if |kinds| == 0 then false
    else kinds[0] == target || HasDiffKind(kinds[1..], target)
  }

  function AssessDifferenceStatus(
    admissibleCount: nat,
    missingCount: nat,
    kinds: seq<DifferenceKind>
  ): DifferenceStatus
    ensures HasDiffKind(kinds, DiffViolation) ==>
      AssessDifferenceStatus(admissibleCount, missingCount, kinds) == StatusObservedViolation
    ensures (HasDiffKind(kinds, DiffUnknown) || admissibleCount == 0 || missingCount > 0) ==>
      AssessDifferenceStatus(admissibleCount, missingCount, kinds) != StatusObservedConformance
    ensures AssessDifferenceStatus(admissibleCount, missingCount, kinds) == StatusObservedConformance ==>
      (admissibleCount > 0 && missingCount == 0 &&
       !HasDiffKind(kinds, DiffViolation) && !HasDiffKind(kinds, DiffUnknown))
  {
    var coverageComplete := admissibleCount > 0 && missingCount == 0;
    if HasDiffKind(kinds, DiffViolation) then
      StatusObservedViolation
    else if coverageComplete && !HasDiffKind(kinds, DiffUnknown) then
      StatusObservedConformance
    else
      StatusUnknown
  }

  function HasMethodStatus(statuses: seq<ChangeMethodStatus>, target: ChangeMethodStatus): bool
    ensures HasMethodStatus(statuses, target) <==> (exists i :: 0 <= i < |statuses| && statuses[i] == target)
  {
    if |statuses| == 0 then false
    else statuses[0] == target || HasMethodStatus(statuses[1..], target)
  }

  function AllConformingOrVerified(statuses: seq<ChangeMethodStatus>): bool
    ensures AllConformingOrVerified(statuses) <==>
      (forall i :: 0 <= i < |statuses| ==>
        statuses[i] == MethodObservedConformance || statuses[i] == MethodVerified)
  {
    if |statuses| == 0 then true
    else (statuses[0] == MethodObservedConformance || statuses[0] == MethodVerified) &&
         AllConformingOrVerified(statuses[1..])
  }

  function ConcludeChangeMethods(statuses: seq<ChangeMethodStatus>): ChangeConclusion
    ensures HasMethodStatus(statuses, MethodObservedViolation) ==>
      ConcludeChangeMethods(statuses) == ConclObservedViolation
    ensures (!HasMethodStatus(statuses, MethodObservedViolation) && HasMethodStatus(statuses, MethodProofRejected)) ==>
      ConcludeChangeMethods(statuses) == ConclProofRejected
    ensures |statuses| == 0 ==>
      ConcludeChangeMethods(statuses) == ConclUnsupported
    ensures (ConcludeChangeMethods(statuses) == ConclModelVerified ||
             ConcludeChangeMethods(statuses) == ConclObservedConformance) ==>
      (|statuses| > 0 && AllConformingOrVerified(statuses))
  {
    if HasMethodStatus(statuses, MethodObservedViolation) then
      ConclObservedViolation
    else if HasMethodStatus(statuses, MethodProofRejected) then
      ConclProofRejected
    else if |statuses| == 0 then
      ConclUnsupported
    else if !AllConformingOrVerified(statuses) then
      ConclUnknown
    else if HasMethodStatus(statuses, MethodVerified) then
      ConclModelVerified
    else
      ConclObservedConformance
  }
}
