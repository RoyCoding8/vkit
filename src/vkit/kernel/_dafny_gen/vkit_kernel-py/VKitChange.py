import sys
from typing import Callable, Any, TypeVar, NamedTuple
from math import floor
from itertools import count

import module_ as module_
import _dafny as _dafny
import System_ as System_

# Module: VKitChange

class default__:
    def  __init__(self):
        pass

    @staticmethod
    def SeqToSet(xs):
        def iife0_():
            coll0_ = _dafny.Set()
            compr_0_: int
            for compr_0_ in _dafny.IntegerRange(0, len(xs)):
                d_0_i_: int = compr_0_
                if ((0) <= (d_0_i_)) and ((d_0_i_) < (len(xs))):
                    coll0_ = coll0_.union(_dafny.Set([(xs)[d_0_i_]]))
            return _dafny.Set(coll0_)
        return iife0_()
        

    @staticmethod
    def OutputsSeq(c, token):
        if (token) in ((c).allowedOutputs):
            return ((c).allowedOutputs)[token]
        elif True:
            return _dafny.SeqWithoutIsStrInference([])

    @staticmethod
    def OutputsSet(c, token):
        return default__.SeqToSet(default__.OutputsSeq(c, token))

    @staticmethod
    def FirstMissingInput(inputs, target):
        while True:
            with _dafny.label():
                if (len(inputs)) == (0):
                    return Option_None()
                elif not(((inputs)[0]) in (target)):
                    return Option_Some((inputs)[0])
                elif True:
                    in0_ = _dafny.SeqWithoutIsStrInference((inputs)[1::])
                    in1_ = target
                    inputs = in0_
                    target = in1_
                    raise _dafny.TailCall()
                break

    @staticmethod
    def FirstExtraOutput(outs, allowed):
        while True:
            with _dafny.label():
                if (len(outs)) == (0):
                    return Option_None()
                elif not(((outs)[0]) in (allowed)):
                    return Option_Some((outs)[0])
                elif True:
                    in0_ = _dafny.SeqWithoutIsStrInference((outs)[1::])
                    in1_ = allowed
                    outs = in0_
                    allowed = in1_
                    raise _dafny.TailCall()
                break

    @staticmethod
    def FirstPostWitness(inputs, oldC, newC):
        while True:
            with _dafny.label():
                if (len(inputs)) == (0):
                    return Option_None()
                elif True:
                    d_0_token_ = (inputs)[0]
                    d_1_extra_ = default__.FirstExtraOutput(default__.OutputsSeq(newC, d_0_token_), default__.OutputsSet(oldC, d_0_token_))
                    if (d_1_extra_).is_Some:
                        return Option_Some((d_0_token_, (d_1_extra_).val))
                    elif True:
                        in0_ = _dafny.SeqWithoutIsStrInference((inputs)[1::])
                        in1_ = oldC
                        in2_ = newC
                        inputs = in0_
                        oldC = in1_
                        newC = in2_
                        raise _dafny.TailCall()
                break

    @staticmethod
    def Refines(oldC, newC):
        d_0_inW_ = default__.FirstMissingInput((oldC).admissibleInputs, default__.SeqToSet((newC).admissibleInputs))
        d_1_outW_ = default__.FirstPostWitness((oldC).admissibleInputs, oldC, newC)
        return RefinementResult_RefinementResult((d_0_inW_).is_None, (d_1_outW_).is_None, d_0_inW_, d_1_outW_)

    @staticmethod
    def RefinesHolds(r):
        return ((r).preconditionIncluded) and ((r).postconditionIncluded)

    @staticmethod
    def CompareContracts(oldC, newC):
        if ((oldC).domainDigest) != ((newC).domainDigest):
            return ComparisonResult_ComparisonResult(ComparisonKind_CompUnknown(), Option_None(), Option_None())
        elif True:
            d_0_o2n_ = default__.Refines(oldC, newC)
            d_1_n2o_ = default__.Refines(newC, oldC)
            d_2_kind_ = (ComparisonKind_CompVacuous() if ((len((oldC).admissibleInputs)) == (0)) or ((len((newC).admissibleInputs)) == (0)) else (ComparisonKind_CompEquivalent() if (default__.RefinesHolds(d_0_o2n_)) and (default__.RefinesHolds(d_1_n2o_)) else (ComparisonKind_CompStrengthens() if default__.RefinesHolds(d_0_o2n_) else (ComparisonKind_CompWeakens() if default__.RefinesHolds(d_1_n2o_) else ComparisonKind_CompIncomparable()))))
            return ComparisonResult_ComparisonResult(d_2_kind_, Option_Some(d_0_o2n_), Option_Some(d_1_n2o_))

    @staticmethod
    def FirstEntailmentOutputWitness(inputs, claimInputs, intentC, claimC):
        while True:
            with _dafny.label():
                if (len(inputs)) == (0):
                    return Option_None()
                elif True:
                    d_0_token_ = (inputs)[0]
                    if (d_0_token_) in (claimInputs):
                        d_1_extra_ = default__.FirstExtraOutput(default__.OutputsSeq(intentC, d_0_token_), default__.OutputsSet(claimC, d_0_token_))
                        if (d_1_extra_).is_Some:
                            return Option_Some((d_0_token_, (d_1_extra_).val))
                        elif True:
                            in0_ = _dafny.SeqWithoutIsStrInference((inputs)[1::])
                            in1_ = claimInputs
                            in2_ = intentC
                            in3_ = claimC
                            inputs = in0_
                            claimInputs = in1_
                            intentC = in2_
                            claimC = in3_
                            raise _dafny.TailCall()
                    elif True:
                        in4_ = _dafny.SeqWithoutIsStrInference((inputs)[1::])
                        in5_ = claimInputs
                        in6_ = intentC
                        in7_ = claimC
                        inputs = in4_
                        claimInputs = in5_
                        intentC = in6_
                        claimC = in7_
                        raise _dafny.TailCall()
                break

    @staticmethod
    def IntentEntailsClaim(intentC, claimC):
        if ((intentC).domainDigest) != ((claimC).domainDigest):
            return EntailmentResult_EntailmentResult(EntailmentKind_EntUnknown(), Option_None(), Option_None(), Option_None(), Option_None())
        elif True:
            d_0_claimSet_ = default__.SeqToSet((claimC).admissibleInputs)
            d_1_inW_ = default__.FirstMissingInput((intentC).admissibleInputs, d_0_claimSet_)
            d_2_outW_ = default__.FirstEntailmentOutputWitness((intentC).admissibleInputs, d_0_claimSet_, intentC, claimC)
            d_3_inOk_ = (d_1_inW_).is_None
            d_4_outOk_ = (d_2_outW_).is_None
            d_5_kind_ = (EntailmentKind_EntVacuous() if (len((intentC).admissibleInputs)) == (0) else (EntailmentKind_EntEntailed() if (d_3_inOk_) and (d_4_outOk_) else EntailmentKind_EntNotEntailed()))
            return EntailmentResult_EntailmentResult(d_5_kind_, Option_Some(d_3_inOk_), Option_Some(d_4_outOk_), d_1_inW_, d_2_outW_)

    @staticmethod
    def FilterInSet(xs, allowed):
        d_0___accumulator_ = _dafny.SeqWithoutIsStrInference([])
        while True:
            with _dafny.label():
                if (len(xs)) == (0):
                    return (d_0___accumulator_) + (_dafny.SeqWithoutIsStrInference([]))
                elif ((xs)[0]) in (allowed):
                    d_0___accumulator_ = (d_0___accumulator_) + (_dafny.SeqWithoutIsStrInference([(xs)[0]]))
                    in0_ = _dafny.SeqWithoutIsStrInference((xs)[1::])
                    in1_ = allowed
                    xs = in0_
                    allowed = in1_
                    raise _dafny.TailCall()
                elif True:
                    in2_ = _dafny.SeqWithoutIsStrInference((xs)[1::])
                    in3_ = allowed
                    xs = in2_
                    allowed = in3_
                    raise _dafny.TailCall()
                break

    @staticmethod
    def FirstEmptyIntersection(inputs, intentC, assumptionsC):
        while True:
            with _dafny.label():
                if (len(inputs)) == (0):
                    return Option_None()
                elif True:
                    d_0_token_ = (inputs)[0]
                    d_1_inter_ = default__.FilterInSet(default__.OutputsSeq(intentC, d_0_token_), default__.OutputsSet(assumptionsC, d_0_token_))
                    if (len(d_1_inter_)) == (0):
                        return Option_Some(d_0_token_)
                    elif True:
                        in0_ = _dafny.SeqWithoutIsStrInference((inputs)[1::])
                        in1_ = intentC
                        in2_ = assumptionsC
                        inputs = in0_
                        intentC = in1_
                        assumptionsC = in2_
                        raise _dafny.TailCall()
                break

    @staticmethod
    def BuildConstrainedOutputs(inputs, intentC, assumptionsC):
        def iife0_():
            coll0_ = _dafny.Map()
            compr_0_: int
            for compr_0_ in _dafny.IntegerRange(0, len(inputs)):
                d_0_i_: int = compr_0_
                if ((0) <= (d_0_i_)) and ((d_0_i_) < (len(inputs))):
                    coll0_[(inputs)[d_0_i_]] = default__.FilterInSet(default__.OutputsSeq(intentC, (inputs)[d_0_i_]), default__.OutputsSet(assumptionsC, (inputs)[d_0_i_]))
            return _dafny.Map(coll0_)
        return iife0_()
        

    @staticmethod
    def CheckDelegation(intentDigest, basisIntentDigest, intentC, baselineC, assumptionsC, claimC, domainObservations, nearMissInput, nearMissOutput):
        if (basisIntentDigest) != (intentDigest):
            return DelegationVerdict_DelegationRejected(DelegationError_ErrDifferentIntent(), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
        elif ((((baselineC).domainDigest) != ((intentC).domainDigest)) or (((assumptionsC).domainDigest) != ((intentC).domainDigest))) or (((claimC).domainDigest) != ((intentC).domainDigest)):
            return DelegationVerdict_DelegationRejected(DelegationError_ErrDifferentDomains(), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
        elif (len((intentC).admissibleInputs)) == (0):
            return DelegationVerdict_DelegationRejected(DelegationError_ErrEmptyLegalInputs(), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
        elif True:
            d_0_legalInputs_ = default__.SeqToSet((intentC).admissibleInputs)
            if (((default__.SeqToSet((baselineC).admissibleInputs)) != (d_0_legalInputs_)) or ((default__.SeqToSet((assumptionsC).admissibleInputs)) != (d_0_legalInputs_))) or ((default__.SeqToSet((claimC).admissibleInputs)) != (d_0_legalInputs_)):
                return DelegationVerdict_DelegationRejected(DelegationError_ErrDifferentLegalInputs(), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
            elif True:
                d_1_emptyInter_ = default__.FirstEmptyIntersection((intentC).admissibleInputs, intentC, assumptionsC)
                if (d_1_emptyInter_).is_Some:
                    return DelegationVerdict_DelegationRejected(DelegationError_ErrEmptyIntersection(), (d_1_emptyInter_).val, _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
                elif True:
                    d_2_constrained_ = Contract_Contract((intentC).domainDigest, (intentC).admissibleInputs, default__.BuildConstrainedOutputs((intentC).admissibleInputs, intentC, assumptionsC))
                    d_3_entailment_ = default__.IntentEntailsClaim(d_2_constrained_, claimC)
                    if ((d_3_entailment_).kind) != (EntailmentKind_EntEntailed()):
                        source0_ = (d_3_entailment_).outputWitness
                        if True:
                            if source0_.is_Some:
                                d_4_pair_ = source0_.val
                                return DelegationVerdict_DelegationRejected(DelegationError_ErrNotEntailed(), (d_4_pair_)[0], (d_4_pair_)[1])
                        if True:
                            return DelegationVerdict_DelegationRejected(DelegationError_ErrNotEntailed(), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
                    elif True:
                        d_5_cmp_ = default__.CompareContracts(baselineC, claimC)
                        if ((d_5_cmp_).kind) != (ComparisonKind_CompStrengthens()):
                            return DelegationVerdict_DelegationRejected(DelegationError_ErrNotStrictStrengthening(), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
                        elif True:
                            source1_ = (d_5_cmp_).newToOld
                            if True:
                                if source1_.is_None:
                                    return DelegationVerdict_DelegationRejected(DelegationError_ErrMissingStrictnessWitness(), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
                            if True:
                                d_6_n2o_ = source1_.val
                                source2_ = (d_6_n2o_).outputWitness
                                if True:
                                    if source2_.is_None:
                                        return DelegationVerdict_DelegationRejected(DelegationError_ErrMissingStrictnessWitness(), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
                                if True:
                                    d_7_w_ = source2_.val
                                    if not((nearMissInput) in (d_0_legalInputs_)):
                                        return DelegationVerdict_DelegationRejected(DelegationError_ErrNearMissInputIllegal(), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
                                    elif not((nearMissOutput) in (domainObservations)):
                                        return DelegationVerdict_DelegationRejected(DelegationError_ErrNearMissOutputOutsideDomain(), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
                                    elif not((nearMissOutput) in (default__.OutputsSet(baselineC, nearMissInput))):
                                        return DelegationVerdict_DelegationRejected(DelegationError_ErrNearMissOutputNotInBaseline(), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
                                    elif (nearMissOutput) in (default__.OutputsSet(intentC, nearMissInput)):
                                        return DelegationVerdict_DelegationRejected(DelegationError_ErrNearMissOutputInIntent(), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
                                    elif (nearMissOutput) in (default__.OutputsSet(claimC, nearMissInput)):
                                        return DelegationVerdict_DelegationRejected(DelegationError_ErrNearMissOutputInClaim(), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
                                    elif True:
                                        return DelegationVerdict_DelegationAccepted((d_7_w_)[0], (d_7_w_)[1])

    @staticmethod
    def ClassifyDifference(baseOutput, candidateOutput, standingOutputs, hasGuards, guardIntersection):
        if not((candidateOutput) in (standingOutputs)):
            return DifferenceKind_DiffViolation()
        elif hasGuards:
            if not((candidateOutput) in (guardIntersection)):
                return DifferenceKind_DiffViolation()
            elif True:
                return DifferenceKind_DiffGuardedRequirementMet()
        elif (baseOutput) == (candidateOutput):
            return DifferenceKind_DiffPreserved()
        elif not((baseOutput) in (standingOutputs)):
            return DifferenceKind_DiffStandingIntentRepair()
        elif True:
            return DifferenceKind_DiffViolation()

    @staticmethod
    def HasDiffKind(kinds, target):
        if (len(kinds)) == (0):
            return False
        elif True:
            return (((kinds)[0]) == (target)) or (default__.HasDiffKind(_dafny.SeqWithoutIsStrInference((kinds)[1::]), target))

    @staticmethod
    def AssessDifferenceStatus(admissibleCount, missingCount, kinds):
        d_0_coverageComplete_ = ((admissibleCount) > (0)) and ((missingCount) == (0))
        if default__.HasDiffKind(kinds, DifferenceKind_DiffViolation()):
            return DifferenceStatus_StatusObservedViolation()
        elif (d_0_coverageComplete_) and (not(default__.HasDiffKind(kinds, DifferenceKind_DiffUnknown()))):
            return DifferenceStatus_StatusObservedConformance()
        elif True:
            return DifferenceStatus_StatusUnknown()

    @staticmethod
    def HasMethodStatus(statuses, target):
        if (len(statuses)) == (0):
            return False
        elif True:
            return (((statuses)[0]) == (target)) or (default__.HasMethodStatus(_dafny.SeqWithoutIsStrInference((statuses)[1::]), target))

    @staticmethod
    def AllConformingOrVerified(statuses):
        if (len(statuses)) == (0):
            return True
        elif True:
            return ((((statuses)[0]) == (ChangeMethodStatus_MethodObservedConformance())) or (((statuses)[0]) == (ChangeMethodStatus_MethodVerified()))) and (default__.AllConformingOrVerified(_dafny.SeqWithoutIsStrInference((statuses)[1::])))

    @staticmethod
    def ConcludeChangeMethods(statuses):
        if default__.HasMethodStatus(statuses, ChangeMethodStatus_MethodObservedViolation()):
            return ChangeConclusion_ConclObservedViolation()
        elif default__.HasMethodStatus(statuses, ChangeMethodStatus_MethodProofRejected()):
            return ChangeConclusion_ConclProofRejected()
        elif (len(statuses)) == (0):
            return ChangeConclusion_ConclUnsupported()
        elif not(default__.AllConformingOrVerified(statuses)):
            return ChangeConclusion_ConclUnknown()
        elif default__.HasMethodStatus(statuses, ChangeMethodStatus_MethodVerified()):
            return ChangeConclusion_ConclModelVerified()
        elif True:
            return ChangeConclusion_ConclObservedConformance()


class Option:
    @classmethod
    def default(cls, ):
        return lambda: Option_None()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_None(self) -> bool:
        return isinstance(self, Option_None)
    @property
    def is_Some(self) -> bool:
        return isinstance(self, Option_Some)

class Option_None(Option, NamedTuple('None_', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.Option.None'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Option_None)
    def __hash__(self) -> int:
        return super().__hash__()

class Option_Some(Option, NamedTuple('Some', [('val', Any)])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.Option.Some({_dafny.string_of(self.val)})'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Option_Some) and self.val == __o.val
    def __hash__(self) -> int:
        return super().__hash__()


class Contract:
    @classmethod
    def default(cls, ):
        return lambda: Contract_Contract(_dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.Seq({}), _dafny.Map({}))
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_Contract(self) -> bool:
        return isinstance(self, Contract_Contract)

class Contract_Contract(Contract, NamedTuple('Contract', [('domainDigest', Any), ('admissibleInputs', Any), ('allowedOutputs', Any)])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.Contract.Contract({self.domainDigest.VerbatimString(True)}, {_dafny.string_of(self.admissibleInputs)}, {_dafny.string_of(self.allowedOutputs)})'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Contract_Contract) and self.domainDigest == __o.domainDigest and self.admissibleInputs == __o.admissibleInputs and self.allowedOutputs == __o.allowedOutputs
    def __hash__(self) -> int:
        return super().__hash__()


class RefinementResult:
    @classmethod
    def default(cls, ):
        return lambda: RefinementResult_RefinementResult(False, False, Option.default()(), Option.default()())
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_RefinementResult(self) -> bool:
        return isinstance(self, RefinementResult_RefinementResult)

class RefinementResult_RefinementResult(RefinementResult, NamedTuple('RefinementResult', [('preconditionIncluded', Any), ('postconditionIncluded', Any), ('inputWitness', Any), ('outputWitness', Any)])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.RefinementResult.RefinementResult({_dafny.string_of(self.preconditionIncluded)}, {_dafny.string_of(self.postconditionIncluded)}, {_dafny.string_of(self.inputWitness)}, {_dafny.string_of(self.outputWitness)})'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, RefinementResult_RefinementResult) and self.preconditionIncluded == __o.preconditionIncluded and self.postconditionIncluded == __o.postconditionIncluded and self.inputWitness == __o.inputWitness and self.outputWitness == __o.outputWitness
    def __hash__(self) -> int:
        return super().__hash__()


class ComparisonKind:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [ComparisonKind_CompEquivalent(), ComparisonKind_CompStrengthens(), ComparisonKind_CompWeakens(), ComparisonKind_CompIncomparable(), ComparisonKind_CompVacuous(), ComparisonKind_CompUnknown()]
    @classmethod
    def default(cls, ):
        return lambda: ComparisonKind_CompEquivalent()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_CompEquivalent(self) -> bool:
        return isinstance(self, ComparisonKind_CompEquivalent)
    @property
    def is_CompStrengthens(self) -> bool:
        return isinstance(self, ComparisonKind_CompStrengthens)
    @property
    def is_CompWeakens(self) -> bool:
        return isinstance(self, ComparisonKind_CompWeakens)
    @property
    def is_CompIncomparable(self) -> bool:
        return isinstance(self, ComparisonKind_CompIncomparable)
    @property
    def is_CompVacuous(self) -> bool:
        return isinstance(self, ComparisonKind_CompVacuous)
    @property
    def is_CompUnknown(self) -> bool:
        return isinstance(self, ComparisonKind_CompUnknown)

class ComparisonKind_CompEquivalent(ComparisonKind, NamedTuple('CompEquivalent', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ComparisonKind.CompEquivalent'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ComparisonKind_CompEquivalent)
    def __hash__(self) -> int:
        return super().__hash__()

class ComparisonKind_CompStrengthens(ComparisonKind, NamedTuple('CompStrengthens', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ComparisonKind.CompStrengthens'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ComparisonKind_CompStrengthens)
    def __hash__(self) -> int:
        return super().__hash__()

class ComparisonKind_CompWeakens(ComparisonKind, NamedTuple('CompWeakens', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ComparisonKind.CompWeakens'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ComparisonKind_CompWeakens)
    def __hash__(self) -> int:
        return super().__hash__()

class ComparisonKind_CompIncomparable(ComparisonKind, NamedTuple('CompIncomparable', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ComparisonKind.CompIncomparable'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ComparisonKind_CompIncomparable)
    def __hash__(self) -> int:
        return super().__hash__()

class ComparisonKind_CompVacuous(ComparisonKind, NamedTuple('CompVacuous', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ComparisonKind.CompVacuous'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ComparisonKind_CompVacuous)
    def __hash__(self) -> int:
        return super().__hash__()

class ComparisonKind_CompUnknown(ComparisonKind, NamedTuple('CompUnknown', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ComparisonKind.CompUnknown'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ComparisonKind_CompUnknown)
    def __hash__(self) -> int:
        return super().__hash__()


class ComparisonResult:
    @classmethod
    def default(cls, ):
        return lambda: ComparisonResult_ComparisonResult(ComparisonKind.default()(), Option.default()(), Option.default()())
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_ComparisonResult(self) -> bool:
        return isinstance(self, ComparisonResult_ComparisonResult)

class ComparisonResult_ComparisonResult(ComparisonResult, NamedTuple('ComparisonResult', [('kind', Any), ('oldToNew', Any), ('newToOld', Any)])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ComparisonResult.ComparisonResult({_dafny.string_of(self.kind)}, {_dafny.string_of(self.oldToNew)}, {_dafny.string_of(self.newToOld)})'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ComparisonResult_ComparisonResult) and self.kind == __o.kind and self.oldToNew == __o.oldToNew and self.newToOld == __o.newToOld
    def __hash__(self) -> int:
        return super().__hash__()


class EntailmentKind:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [EntailmentKind_EntEntailed(), EntailmentKind_EntNotEntailed(), EntailmentKind_EntVacuous(), EntailmentKind_EntUnknown()]
    @classmethod
    def default(cls, ):
        return lambda: EntailmentKind_EntEntailed()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_EntEntailed(self) -> bool:
        return isinstance(self, EntailmentKind_EntEntailed)
    @property
    def is_EntNotEntailed(self) -> bool:
        return isinstance(self, EntailmentKind_EntNotEntailed)
    @property
    def is_EntVacuous(self) -> bool:
        return isinstance(self, EntailmentKind_EntVacuous)
    @property
    def is_EntUnknown(self) -> bool:
        return isinstance(self, EntailmentKind_EntUnknown)

class EntailmentKind_EntEntailed(EntailmentKind, NamedTuple('EntEntailed', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.EntailmentKind.EntEntailed'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, EntailmentKind_EntEntailed)
    def __hash__(self) -> int:
        return super().__hash__()

class EntailmentKind_EntNotEntailed(EntailmentKind, NamedTuple('EntNotEntailed', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.EntailmentKind.EntNotEntailed'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, EntailmentKind_EntNotEntailed)
    def __hash__(self) -> int:
        return super().__hash__()

class EntailmentKind_EntVacuous(EntailmentKind, NamedTuple('EntVacuous', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.EntailmentKind.EntVacuous'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, EntailmentKind_EntVacuous)
    def __hash__(self) -> int:
        return super().__hash__()

class EntailmentKind_EntUnknown(EntailmentKind, NamedTuple('EntUnknown', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.EntailmentKind.EntUnknown'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, EntailmentKind_EntUnknown)
    def __hash__(self) -> int:
        return super().__hash__()


class EntailmentResult:
    @classmethod
    def default(cls, ):
        return lambda: EntailmentResult_EntailmentResult(EntailmentKind.default()(), Option.default()(), Option.default()(), Option.default()(), Option.default()())
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_EntailmentResult(self) -> bool:
        return isinstance(self, EntailmentResult_EntailmentResult)

class EntailmentResult_EntailmentResult(EntailmentResult, NamedTuple('EntailmentResult', [('kind', Any), ('inputsIncluded', Any), ('outputsIncluded', Any), ('inputWitness', Any), ('outputWitness', Any)])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.EntailmentResult.EntailmentResult({_dafny.string_of(self.kind)}, {_dafny.string_of(self.inputsIncluded)}, {_dafny.string_of(self.outputsIncluded)}, {_dafny.string_of(self.inputWitness)}, {_dafny.string_of(self.outputWitness)})'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, EntailmentResult_EntailmentResult) and self.kind == __o.kind and self.inputsIncluded == __o.inputsIncluded and self.outputsIncluded == __o.outputsIncluded and self.inputWitness == __o.inputWitness and self.outputWitness == __o.outputWitness
    def __hash__(self) -> int:
        return super().__hash__()


class DelegationError:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [DelegationError_ErrDifferentIntent(), DelegationError_ErrDifferentDomains(), DelegationError_ErrEmptyLegalInputs(), DelegationError_ErrDifferentLegalInputs(), DelegationError_ErrEmptyIntersection(), DelegationError_ErrNotEntailed(), DelegationError_ErrNotStrictStrengthening(), DelegationError_ErrMissingStrictnessWitness(), DelegationError_ErrNearMissInputIllegal(), DelegationError_ErrNearMissOutputOutsideDomain(), DelegationError_ErrNearMissOutputNotInBaseline(), DelegationError_ErrNearMissOutputInIntent(), DelegationError_ErrNearMissOutputInClaim()]
    @classmethod
    def default(cls, ):
        return lambda: DelegationError_ErrDifferentIntent()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_ErrDifferentIntent(self) -> bool:
        return isinstance(self, DelegationError_ErrDifferentIntent)
    @property
    def is_ErrDifferentDomains(self) -> bool:
        return isinstance(self, DelegationError_ErrDifferentDomains)
    @property
    def is_ErrEmptyLegalInputs(self) -> bool:
        return isinstance(self, DelegationError_ErrEmptyLegalInputs)
    @property
    def is_ErrDifferentLegalInputs(self) -> bool:
        return isinstance(self, DelegationError_ErrDifferentLegalInputs)
    @property
    def is_ErrEmptyIntersection(self) -> bool:
        return isinstance(self, DelegationError_ErrEmptyIntersection)
    @property
    def is_ErrNotEntailed(self) -> bool:
        return isinstance(self, DelegationError_ErrNotEntailed)
    @property
    def is_ErrNotStrictStrengthening(self) -> bool:
        return isinstance(self, DelegationError_ErrNotStrictStrengthening)
    @property
    def is_ErrMissingStrictnessWitness(self) -> bool:
        return isinstance(self, DelegationError_ErrMissingStrictnessWitness)
    @property
    def is_ErrNearMissInputIllegal(self) -> bool:
        return isinstance(self, DelegationError_ErrNearMissInputIllegal)
    @property
    def is_ErrNearMissOutputOutsideDomain(self) -> bool:
        return isinstance(self, DelegationError_ErrNearMissOutputOutsideDomain)
    @property
    def is_ErrNearMissOutputNotInBaseline(self) -> bool:
        return isinstance(self, DelegationError_ErrNearMissOutputNotInBaseline)
    @property
    def is_ErrNearMissOutputInIntent(self) -> bool:
        return isinstance(self, DelegationError_ErrNearMissOutputInIntent)
    @property
    def is_ErrNearMissOutputInClaim(self) -> bool:
        return isinstance(self, DelegationError_ErrNearMissOutputInClaim)

class DelegationError_ErrDifferentIntent(DelegationError, NamedTuple('ErrDifferentIntent', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationError.ErrDifferentIntent'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationError_ErrDifferentIntent)
    def __hash__(self) -> int:
        return super().__hash__()

class DelegationError_ErrDifferentDomains(DelegationError, NamedTuple('ErrDifferentDomains', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationError.ErrDifferentDomains'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationError_ErrDifferentDomains)
    def __hash__(self) -> int:
        return super().__hash__()

class DelegationError_ErrEmptyLegalInputs(DelegationError, NamedTuple('ErrEmptyLegalInputs', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationError.ErrEmptyLegalInputs'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationError_ErrEmptyLegalInputs)
    def __hash__(self) -> int:
        return super().__hash__()

class DelegationError_ErrDifferentLegalInputs(DelegationError, NamedTuple('ErrDifferentLegalInputs', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationError.ErrDifferentLegalInputs'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationError_ErrDifferentLegalInputs)
    def __hash__(self) -> int:
        return super().__hash__()

class DelegationError_ErrEmptyIntersection(DelegationError, NamedTuple('ErrEmptyIntersection', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationError.ErrEmptyIntersection'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationError_ErrEmptyIntersection)
    def __hash__(self) -> int:
        return super().__hash__()

class DelegationError_ErrNotEntailed(DelegationError, NamedTuple('ErrNotEntailed', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationError.ErrNotEntailed'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationError_ErrNotEntailed)
    def __hash__(self) -> int:
        return super().__hash__()

class DelegationError_ErrNotStrictStrengthening(DelegationError, NamedTuple('ErrNotStrictStrengthening', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationError.ErrNotStrictStrengthening'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationError_ErrNotStrictStrengthening)
    def __hash__(self) -> int:
        return super().__hash__()

class DelegationError_ErrMissingStrictnessWitness(DelegationError, NamedTuple('ErrMissingStrictnessWitness', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationError.ErrMissingStrictnessWitness'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationError_ErrMissingStrictnessWitness)
    def __hash__(self) -> int:
        return super().__hash__()

class DelegationError_ErrNearMissInputIllegal(DelegationError, NamedTuple('ErrNearMissInputIllegal', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationError.ErrNearMissInputIllegal'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationError_ErrNearMissInputIllegal)
    def __hash__(self) -> int:
        return super().__hash__()

class DelegationError_ErrNearMissOutputOutsideDomain(DelegationError, NamedTuple('ErrNearMissOutputOutsideDomain', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationError.ErrNearMissOutputOutsideDomain'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationError_ErrNearMissOutputOutsideDomain)
    def __hash__(self) -> int:
        return super().__hash__()

class DelegationError_ErrNearMissOutputNotInBaseline(DelegationError, NamedTuple('ErrNearMissOutputNotInBaseline', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationError.ErrNearMissOutputNotInBaseline'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationError_ErrNearMissOutputNotInBaseline)
    def __hash__(self) -> int:
        return super().__hash__()

class DelegationError_ErrNearMissOutputInIntent(DelegationError, NamedTuple('ErrNearMissOutputInIntent', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationError.ErrNearMissOutputInIntent'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationError_ErrNearMissOutputInIntent)
    def __hash__(self) -> int:
        return super().__hash__()

class DelegationError_ErrNearMissOutputInClaim(DelegationError, NamedTuple('ErrNearMissOutputInClaim', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationError.ErrNearMissOutputInClaim'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationError_ErrNearMissOutputInClaim)
    def __hash__(self) -> int:
        return super().__hash__()


class DelegationVerdict:
    @classmethod
    def default(cls, ):
        return lambda: DelegationVerdict_DelegationAccepted(_dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")), _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "")))
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_DelegationAccepted(self) -> bool:
        return isinstance(self, DelegationVerdict_DelegationAccepted)
    @property
    def is_DelegationRejected(self) -> bool:
        return isinstance(self, DelegationVerdict_DelegationRejected)

class DelegationVerdict_DelegationAccepted(DelegationVerdict, NamedTuple('DelegationAccepted', [('strictnessInput', Any), ('strictnessOutput', Any)])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationVerdict.DelegationAccepted({self.strictnessInput.VerbatimString(True)}, {self.strictnessOutput.VerbatimString(True)})'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationVerdict_DelegationAccepted) and self.strictnessInput == __o.strictnessInput and self.strictnessOutput == __o.strictnessOutput
    def __hash__(self) -> int:
        return super().__hash__()

class DelegationVerdict_DelegationRejected(DelegationVerdict, NamedTuple('DelegationRejected', [('error', Any), ('detailInput', Any), ('detailOutput', Any)])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DelegationVerdict.DelegationRejected({_dafny.string_of(self.error)}, {self.detailInput.VerbatimString(True)}, {self.detailOutput.VerbatimString(True)})'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DelegationVerdict_DelegationRejected) and self.error == __o.error and self.detailInput == __o.detailInput and self.detailOutput == __o.detailOutput
    def __hash__(self) -> int:
        return super().__hash__()


class DifferenceKind:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [DifferenceKind_DiffPreserved(), DifferenceKind_DiffGuardedRequirementMet(), DifferenceKind_DiffStandingIntentRepair(), DifferenceKind_DiffViolation(), DifferenceKind_DiffUnknown()]
    @classmethod
    def default(cls, ):
        return lambda: DifferenceKind_DiffPreserved()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_DiffPreserved(self) -> bool:
        return isinstance(self, DifferenceKind_DiffPreserved)
    @property
    def is_DiffGuardedRequirementMet(self) -> bool:
        return isinstance(self, DifferenceKind_DiffGuardedRequirementMet)
    @property
    def is_DiffStandingIntentRepair(self) -> bool:
        return isinstance(self, DifferenceKind_DiffStandingIntentRepair)
    @property
    def is_DiffViolation(self) -> bool:
        return isinstance(self, DifferenceKind_DiffViolation)
    @property
    def is_DiffUnknown(self) -> bool:
        return isinstance(self, DifferenceKind_DiffUnknown)

class DifferenceKind_DiffPreserved(DifferenceKind, NamedTuple('DiffPreserved', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DifferenceKind.DiffPreserved'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DifferenceKind_DiffPreserved)
    def __hash__(self) -> int:
        return super().__hash__()

class DifferenceKind_DiffGuardedRequirementMet(DifferenceKind, NamedTuple('DiffGuardedRequirementMet', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DifferenceKind.DiffGuardedRequirementMet'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DifferenceKind_DiffGuardedRequirementMet)
    def __hash__(self) -> int:
        return super().__hash__()

class DifferenceKind_DiffStandingIntentRepair(DifferenceKind, NamedTuple('DiffStandingIntentRepair', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DifferenceKind.DiffStandingIntentRepair'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DifferenceKind_DiffStandingIntentRepair)
    def __hash__(self) -> int:
        return super().__hash__()

class DifferenceKind_DiffViolation(DifferenceKind, NamedTuple('DiffViolation', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DifferenceKind.DiffViolation'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DifferenceKind_DiffViolation)
    def __hash__(self) -> int:
        return super().__hash__()

class DifferenceKind_DiffUnknown(DifferenceKind, NamedTuple('DiffUnknown', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DifferenceKind.DiffUnknown'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DifferenceKind_DiffUnknown)
    def __hash__(self) -> int:
        return super().__hash__()


class DifferenceStatus:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [DifferenceStatus_StatusObservedConformance(), DifferenceStatus_StatusObservedViolation(), DifferenceStatus_StatusUnknown()]
    @classmethod
    def default(cls, ):
        return lambda: DifferenceStatus_StatusObservedConformance()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_StatusObservedConformance(self) -> bool:
        return isinstance(self, DifferenceStatus_StatusObservedConformance)
    @property
    def is_StatusObservedViolation(self) -> bool:
        return isinstance(self, DifferenceStatus_StatusObservedViolation)
    @property
    def is_StatusUnknown(self) -> bool:
        return isinstance(self, DifferenceStatus_StatusUnknown)

class DifferenceStatus_StatusObservedConformance(DifferenceStatus, NamedTuple('StatusObservedConformance', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DifferenceStatus.StatusObservedConformance'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DifferenceStatus_StatusObservedConformance)
    def __hash__(self) -> int:
        return super().__hash__()

class DifferenceStatus_StatusObservedViolation(DifferenceStatus, NamedTuple('StatusObservedViolation', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DifferenceStatus.StatusObservedViolation'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DifferenceStatus_StatusObservedViolation)
    def __hash__(self) -> int:
        return super().__hash__()

class DifferenceStatus_StatusUnknown(DifferenceStatus, NamedTuple('StatusUnknown', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.DifferenceStatus.StatusUnknown'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DifferenceStatus_StatusUnknown)
    def __hash__(self) -> int:
        return super().__hash__()


class ChangeMethodStatus:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [ChangeMethodStatus_MethodObservedViolation(), ChangeMethodStatus_MethodProofRejected(), ChangeMethodStatus_MethodObservedConformance(), ChangeMethodStatus_MethodVerified(), ChangeMethodStatus_MethodUnknown(), ChangeMethodStatus_MethodOther()]
    @classmethod
    def default(cls, ):
        return lambda: ChangeMethodStatus_MethodObservedViolation()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_MethodObservedViolation(self) -> bool:
        return isinstance(self, ChangeMethodStatus_MethodObservedViolation)
    @property
    def is_MethodProofRejected(self) -> bool:
        return isinstance(self, ChangeMethodStatus_MethodProofRejected)
    @property
    def is_MethodObservedConformance(self) -> bool:
        return isinstance(self, ChangeMethodStatus_MethodObservedConformance)
    @property
    def is_MethodVerified(self) -> bool:
        return isinstance(self, ChangeMethodStatus_MethodVerified)
    @property
    def is_MethodUnknown(self) -> bool:
        return isinstance(self, ChangeMethodStatus_MethodUnknown)
    @property
    def is_MethodOther(self) -> bool:
        return isinstance(self, ChangeMethodStatus_MethodOther)

class ChangeMethodStatus_MethodObservedViolation(ChangeMethodStatus, NamedTuple('MethodObservedViolation', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ChangeMethodStatus.MethodObservedViolation'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ChangeMethodStatus_MethodObservedViolation)
    def __hash__(self) -> int:
        return super().__hash__()

class ChangeMethodStatus_MethodProofRejected(ChangeMethodStatus, NamedTuple('MethodProofRejected', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ChangeMethodStatus.MethodProofRejected'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ChangeMethodStatus_MethodProofRejected)
    def __hash__(self) -> int:
        return super().__hash__()

class ChangeMethodStatus_MethodObservedConformance(ChangeMethodStatus, NamedTuple('MethodObservedConformance', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ChangeMethodStatus.MethodObservedConformance'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ChangeMethodStatus_MethodObservedConformance)
    def __hash__(self) -> int:
        return super().__hash__()

class ChangeMethodStatus_MethodVerified(ChangeMethodStatus, NamedTuple('MethodVerified', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ChangeMethodStatus.MethodVerified'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ChangeMethodStatus_MethodVerified)
    def __hash__(self) -> int:
        return super().__hash__()

class ChangeMethodStatus_MethodUnknown(ChangeMethodStatus, NamedTuple('MethodUnknown', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ChangeMethodStatus.MethodUnknown'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ChangeMethodStatus_MethodUnknown)
    def __hash__(self) -> int:
        return super().__hash__()

class ChangeMethodStatus_MethodOther(ChangeMethodStatus, NamedTuple('MethodOther', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ChangeMethodStatus.MethodOther'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ChangeMethodStatus_MethodOther)
    def __hash__(self) -> int:
        return super().__hash__()


class ChangeConclusion:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [ChangeConclusion_ConclObservedViolation(), ChangeConclusion_ConclProofRejected(), ChangeConclusion_ConclUnsupported(), ChangeConclusion_ConclUnknown(), ChangeConclusion_ConclModelVerified(), ChangeConclusion_ConclObservedConformance()]
    @classmethod
    def default(cls, ):
        return lambda: ChangeConclusion_ConclObservedViolation()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_ConclObservedViolation(self) -> bool:
        return isinstance(self, ChangeConclusion_ConclObservedViolation)
    @property
    def is_ConclProofRejected(self) -> bool:
        return isinstance(self, ChangeConclusion_ConclProofRejected)
    @property
    def is_ConclUnsupported(self) -> bool:
        return isinstance(self, ChangeConclusion_ConclUnsupported)
    @property
    def is_ConclUnknown(self) -> bool:
        return isinstance(self, ChangeConclusion_ConclUnknown)
    @property
    def is_ConclModelVerified(self) -> bool:
        return isinstance(self, ChangeConclusion_ConclModelVerified)
    @property
    def is_ConclObservedConformance(self) -> bool:
        return isinstance(self, ChangeConclusion_ConclObservedConformance)

class ChangeConclusion_ConclObservedViolation(ChangeConclusion, NamedTuple('ConclObservedViolation', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ChangeConclusion.ConclObservedViolation'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ChangeConclusion_ConclObservedViolation)
    def __hash__(self) -> int:
        return super().__hash__()

class ChangeConclusion_ConclProofRejected(ChangeConclusion, NamedTuple('ConclProofRejected', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ChangeConclusion.ConclProofRejected'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ChangeConclusion_ConclProofRejected)
    def __hash__(self) -> int:
        return super().__hash__()

class ChangeConclusion_ConclUnsupported(ChangeConclusion, NamedTuple('ConclUnsupported', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ChangeConclusion.ConclUnsupported'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ChangeConclusion_ConclUnsupported)
    def __hash__(self) -> int:
        return super().__hash__()

class ChangeConclusion_ConclUnknown(ChangeConclusion, NamedTuple('ConclUnknown', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ChangeConclusion.ConclUnknown'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ChangeConclusion_ConclUnknown)
    def __hash__(self) -> int:
        return super().__hash__()

class ChangeConclusion_ConclModelVerified(ChangeConclusion, NamedTuple('ConclModelVerified', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ChangeConclusion.ConclModelVerified'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ChangeConclusion_ConclModelVerified)
    def __hash__(self) -> int:
        return super().__hash__()

class ChangeConclusion_ConclObservedConformance(ChangeConclusion, NamedTuple('ConclObservedConformance', [])):
    def __dafnystr__(self) -> str:
        return f'VKitChange.ChangeConclusion.ConclObservedConformance'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ChangeConclusion_ConclObservedConformance)
    def __hash__(self) -> int:
        return super().__hash__()

