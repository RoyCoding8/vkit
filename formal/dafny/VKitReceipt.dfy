module VKitReceipt {
  datatype OutcomeResult =
    | OutPass
    | OutFail
    | OutBlocked

  datatype ClaimOutcome =
    | ClaimEstablished
    | ClaimRefuted
    | ClaimUnknown

  datatype CheckKindTag =
    | KindLean
    | KindTlc
    | KindOther

  function DeriveAssurance(
    hasCheck: bool,
    isShadow: bool,
    kind: CheckKindTag,
    customAssurance: string
  ): string
    ensures isShadow ==> DeriveAssurance(hasCheck, isShadow, kind, customAssurance) == "empirical"
    ensures (!isShadow && !hasCheck) ==> DeriveAssurance(hasCheck, isShadow, kind, customAssurance) == "trusted_engine"
    ensures (!isShadow && hasCheck && kind == KindLean) ==> DeriveAssurance(hasCheck, isShadow, kind, customAssurance) == "kernel_proof"
    ensures (!isShadow && hasCheck && kind == KindTlc) ==> DeriveAssurance(hasCheck, isShadow, kind, customAssurance) == "finite_model"
  {
    if isShadow then
      "empirical"
    else if !hasCheck then
      "trusted_engine"
    else
      match kind
      case KindLean => "kernel_proof"
      case KindTlc => "finite_model"
      case KindOther => customAssurance
  }

  function DeriveClaimOutcome(
    result: OutcomeResult,
    isLean: bool,
    isShadow: bool
  ): ClaimOutcome
    ensures isShadow ==> DeriveClaimOutcome(result, isLean, isShadow) == ClaimUnknown
    ensures result != OutPass ==> DeriveClaimOutcome(result, isLean, isShadow) != ClaimEstablished
    ensures DeriveClaimOutcome(result, isLean, isShadow) == ClaimEstablished <==> (result == OutPass && !isShadow)
    ensures (isLean && result == OutFail) ==> DeriveClaimOutcome(result, isLean, isShadow) == ClaimUnknown
  {
    if isShadow then
      ClaimUnknown
    else if isLean && result == OutFail then
      ClaimUnknown
    else
      match result
      case OutPass => ClaimEstablished
      case OutFail => ClaimRefuted
      case OutBlocked => ClaimUnknown
  }

  function VerifyReceiptCore(
    receiptDigestMatches: bool,
    artifactsMatch: bool,
    subjectMatches: bool,
    policyMatches: bool,
    jobIdMatches: bool,
    authorityMatches: bool,
    claimOutcomeConsistent: bool,
    assuranceConsistent: bool
  ): bool
    ensures VerifyReceiptCore(
      receiptDigestMatches, artifactsMatch, subjectMatches, policyMatches,
      jobIdMatches, authorityMatches, claimOutcomeConsistent, assuranceConsistent
    ) <==> (
      receiptDigestMatches && artifactsMatch && subjectMatches && policyMatches &&
      jobIdMatches && authorityMatches && claimOutcomeConsistent && assuranceConsistent
    )
  {
    receiptDigestMatches &&
    artifactsMatch &&
    subjectMatches &&
    policyMatches &&
    jobIdMatches &&
    authorityMatches &&
    claimOutcomeConsistent &&
    assuranceConsistent
  }

  function VerifyPassingReceipt(
    result: OutcomeResult,
    isShadow: bool,
    receiptDigestMatches: bool,
    artifactsMatch: bool,
    subjectMatches: bool,
    policyMatches: bool,
    jobIdMatches: bool,
    authorityMatches: bool,
    claimOutcomeConsistent: bool,
    assuranceConsistent: bool
  ): bool
    ensures result != OutPass ==> !VerifyPassingReceipt(
      result, isShadow, receiptDigestMatches, artifactsMatch, subjectMatches, policyMatches,
      jobIdMatches, authorityMatches, claimOutcomeConsistent, assuranceConsistent
    )
    ensures (!receiptDigestMatches || !artifactsMatch || !subjectMatches || !policyMatches ||
             !jobIdMatches || !authorityMatches || !claimOutcomeConsistent || !assuranceConsistent || isShadow) ==>
      !VerifyPassingReceipt(
        result, isShadow, receiptDigestMatches, artifactsMatch, subjectMatches, policyMatches,
        jobIdMatches, authorityMatches, claimOutcomeConsistent, assuranceConsistent
      )
    ensures VerifyPassingReceipt(
      result, isShadow, receiptDigestMatches, artifactsMatch, subjectMatches, policyMatches,
      jobIdMatches, authorityMatches, claimOutcomeConsistent, assuranceConsistent
    ) ==> (
      result == OutPass && !isShadow &&
      DeriveClaimOutcome(result, false, isShadow) == ClaimEstablished &&
      VerifyReceiptCore(
        receiptDigestMatches, artifactsMatch, subjectMatches, policyMatches,
        jobIdMatches, authorityMatches, claimOutcomeConsistent, assuranceConsistent
      )
    )
  {
    result == OutPass &&
    !isShadow &&
    VerifyReceiptCore(
      receiptDigestMatches, artifactsMatch, subjectMatches, policyMatches,
      jobIdMatches, authorityMatches, claimOutcomeConsistent, assuranceConsistent
    )
  }
}
