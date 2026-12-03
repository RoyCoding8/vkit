import sys
from typing import Callable, Any, TypeVar, NamedTuple
from math import floor
from itertools import count

import module_ as module_
import _dafny as _dafny
import System_ as System_
import VKitChange as VKitChange

# Module: VKitReceipt

class default__:
    def  __init__(self):
        pass

    @staticmethod
    def DeriveAssurance(hasCheck, isShadow, kind, customAssurance):
        if isShadow:
            return _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "empirical"))
        elif not(hasCheck):
            return _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "trusted_engine"))
        elif True:
            source0_ = kind
            if True:
                if source0_.is_KindLean:
                    return _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "kernel_proof"))
            if True:
                if source0_.is_KindTlc:
                    return _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, "finite_model"))
            if True:
                return customAssurance

    @staticmethod
    def DeriveClaimOutcome(result, isLean, isShadow):
        if isShadow:
            return ClaimOutcome_ClaimUnknown()
        elif (isLean) and ((result) == (OutcomeResult_OutFail())):
            return ClaimOutcome_ClaimUnknown()
        elif True:
            source0_ = result
            if True:
                if source0_.is_OutPass:
                    return ClaimOutcome_ClaimEstablished()
            if True:
                if source0_.is_OutFail:
                    return ClaimOutcome_ClaimRefuted()
            if True:
                return ClaimOutcome_ClaimUnknown()

    @staticmethod
    def VerifyReceiptCore(receiptDigestMatches, artifactsMatch, subjectMatches, policyMatches, jobIdMatches, authorityMatches, claimOutcomeConsistent, assuranceConsistent):
        return (((((((receiptDigestMatches) and (artifactsMatch)) and (subjectMatches)) and (policyMatches)) and (jobIdMatches)) and (authorityMatches)) and (claimOutcomeConsistent)) and (assuranceConsistent)

    @staticmethod
    def VerifyPassingReceipt(result, isShadow, receiptDigestMatches, artifactsMatch, subjectMatches, policyMatches, jobIdMatches, authorityMatches, claimOutcomeConsistent, assuranceConsistent):
        return (((result) == (OutcomeResult_OutPass())) and (not(isShadow))) and (default__.VerifyReceiptCore(receiptDigestMatches, artifactsMatch, subjectMatches, policyMatches, jobIdMatches, authorityMatches, claimOutcomeConsistent, assuranceConsistent))


class OutcomeResult:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [OutcomeResult_OutPass(), OutcomeResult_OutFail(), OutcomeResult_OutBlocked()]
    @classmethod
    def default(cls, ):
        return lambda: OutcomeResult_OutPass()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_OutPass(self) -> bool:
        return isinstance(self, OutcomeResult_OutPass)
    @property
    def is_OutFail(self) -> bool:
        return isinstance(self, OutcomeResult_OutFail)
    @property
    def is_OutBlocked(self) -> bool:
        return isinstance(self, OutcomeResult_OutBlocked)

class OutcomeResult_OutPass(OutcomeResult, NamedTuple('OutPass', [])):
    def __dafnystr__(self) -> str:
        return f'VKitReceipt.OutcomeResult.OutPass'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, OutcomeResult_OutPass)
    def __hash__(self) -> int:
        return super().__hash__()

class OutcomeResult_OutFail(OutcomeResult, NamedTuple('OutFail', [])):
    def __dafnystr__(self) -> str:
        return f'VKitReceipt.OutcomeResult.OutFail'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, OutcomeResult_OutFail)
    def __hash__(self) -> int:
        return super().__hash__()

class OutcomeResult_OutBlocked(OutcomeResult, NamedTuple('OutBlocked', [])):
    def __dafnystr__(self) -> str:
        return f'VKitReceipt.OutcomeResult.OutBlocked'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, OutcomeResult_OutBlocked)
    def __hash__(self) -> int:
        return super().__hash__()


class ClaimOutcome:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [ClaimOutcome_ClaimEstablished(), ClaimOutcome_ClaimRefuted(), ClaimOutcome_ClaimUnknown()]
    @classmethod
    def default(cls, ):
        return lambda: ClaimOutcome_ClaimEstablished()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_ClaimEstablished(self) -> bool:
        return isinstance(self, ClaimOutcome_ClaimEstablished)
    @property
    def is_ClaimRefuted(self) -> bool:
        return isinstance(self, ClaimOutcome_ClaimRefuted)
    @property
    def is_ClaimUnknown(self) -> bool:
        return isinstance(self, ClaimOutcome_ClaimUnknown)

class ClaimOutcome_ClaimEstablished(ClaimOutcome, NamedTuple('ClaimEstablished', [])):
    def __dafnystr__(self) -> str:
        return f'VKitReceipt.ClaimOutcome.ClaimEstablished'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ClaimOutcome_ClaimEstablished)
    def __hash__(self) -> int:
        return super().__hash__()

class ClaimOutcome_ClaimRefuted(ClaimOutcome, NamedTuple('ClaimRefuted', [])):
    def __dafnystr__(self) -> str:
        return f'VKitReceipt.ClaimOutcome.ClaimRefuted'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ClaimOutcome_ClaimRefuted)
    def __hash__(self) -> int:
        return super().__hash__()

class ClaimOutcome_ClaimUnknown(ClaimOutcome, NamedTuple('ClaimUnknown', [])):
    def __dafnystr__(self) -> str:
        return f'VKitReceipt.ClaimOutcome.ClaimUnknown'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, ClaimOutcome_ClaimUnknown)
    def __hash__(self) -> int:
        return super().__hash__()


class CheckKindTag:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [CheckKindTag_KindLean(), CheckKindTag_KindTlc(), CheckKindTag_KindOther()]
    @classmethod
    def default(cls, ):
        return lambda: CheckKindTag_KindLean()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_KindLean(self) -> bool:
        return isinstance(self, CheckKindTag_KindLean)
    @property
    def is_KindTlc(self) -> bool:
        return isinstance(self, CheckKindTag_KindTlc)
    @property
    def is_KindOther(self) -> bool:
        return isinstance(self, CheckKindTag_KindOther)

class CheckKindTag_KindLean(CheckKindTag, NamedTuple('KindLean', [])):
    def __dafnystr__(self) -> str:
        return f'VKitReceipt.CheckKindTag.KindLean'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, CheckKindTag_KindLean)
    def __hash__(self) -> int:
        return super().__hash__()

class CheckKindTag_KindTlc(CheckKindTag, NamedTuple('KindTlc', [])):
    def __dafnystr__(self) -> str:
        return f'VKitReceipt.CheckKindTag.KindTlc'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, CheckKindTag_KindTlc)
    def __hash__(self) -> int:
        return super().__hash__()

class CheckKindTag_KindOther(CheckKindTag, NamedTuple('KindOther', [])):
    def __dafnystr__(self) -> str:
        return f'VKitReceipt.CheckKindTag.KindOther'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, CheckKindTag_KindOther)
    def __hash__(self) -> int:
        return super().__hash__()

