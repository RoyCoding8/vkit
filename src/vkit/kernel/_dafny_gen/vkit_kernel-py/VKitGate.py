import sys
from typing import Callable, Any, TypeVar, NamedTuple
from math import floor
from itertools import count

import module_ as module_
import _dafny as _dafny
import System_ as System_
import VKitChange as VKitChange
import VKitReceipt as VKitReceipt
import VKitAcceptance as VKitAcceptance
import VKitBudgets as VKitBudgets

# Module: VKitGate

class default__:
    def  __init__(self):
        pass

    @staticmethod
    def VerdictSeverity(v):
        source0_ = v
        if True:
            if source0_.is_Ready:
                return 0
        if True:
            if source0_.is_ReadyScoped:
                return 1
        if True:
            if source0_.is_GateBlocked:
                return 2
        if True:
            return 3

    @staticmethod
    def HasFreshness(items, target):
        if (len(items)) == (0):
            return False
        elif True:
            return (((items)[0]) == (target)) or (default__.HasFreshness(_dafny.SeqWithoutIsStrInference((items)[1::]), target))

    @staticmethod
    def AllFreshPass(items):
        if (len(items)) == (0):
            return True
        elif True:
            return (((items)[0]) == (Freshness_FreshPass())) and (default__.AllFreshPass(_dafny.SeqWithoutIsStrInference((items)[1::])))

    @staticmethod
    def FirstBlockedReason(items):
        if default__.HasFreshness(items, Freshness_FreshBlocked()):
            return GateReason_ReasonFreshBlocked()
        elif default__.HasFreshness(items, Freshness_Blocked()):
            return GateReason_ReasonBlocked()
        elif default__.HasFreshness(items, Freshness_Stale()):
            return GateReason_ReasonStale()
        elif True:
            return GateReason_ReasonMissing()

    @staticmethod
    def DecideGate(checks, requiredFormal, hasInventory, hasGhosts, hasWeakened, hasIncomparable, hasUncovered):
        d_0_combined_ = (checks) + (requiredFormal)
        if hasWeakened:
            return GateDecision_GateDecision(Verdict_Rejected(), GateReason_ReasonWeakenedCheck())
        elif hasIncomparable:
            return GateDecision_GateDecision(Verdict_GateBlocked(), GateReason_ReasonIncomparable())
        elif (((len(checks)) == (0)) and ((len(requiredFormal)) == (0))) and (not(hasGhosts)):
            return GateDecision_GateDecision(Verdict_GateBlocked(), GateReason_ReasonNoChecks())
        elif (not(hasInventory)) and (((len(checks)) > (0)) or ((len(requiredFormal)) > (0))):
            return GateDecision_GateDecision(Verdict_Rejected(), GateReason_ReasonMissingInventory())
        elif hasGhosts:
            return GateDecision_GateDecision(Verdict_Rejected(), GateReason_ReasonObligationRemoved())
        elif default__.HasFreshness(d_0_combined_, Freshness_FreshFail()):
            return GateDecision_GateDecision(Verdict_Rejected(), GateReason_ReasonFreshFail())
        elif default__.HasFreshness(d_0_combined_, Freshness_NotApproved()):
            return GateDecision_GateDecision(Verdict_Rejected(), GateReason_ReasonNotApproved())
        elif default__.AllFreshPass(d_0_combined_):
            if hasUncovered:
                return GateDecision_GateDecision(Verdict_ReadyScoped(), GateReason_ReasonUncoveredChange())
            elif True:
                return GateDecision_GateDecision(Verdict_Ready(), GateReason_ReasonReady())
        elif True:
            return GateDecision_GateDecision(Verdict_GateBlocked(), default__.FirstBlockedReason(d_0_combined_))


class Freshness:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [Freshness_FreshPass(), Freshness_FreshFail(), Freshness_FreshBlocked(), Freshness_Stale(), Freshness_Missing(), Freshness_NotApproved(), Freshness_Blocked()]
    @classmethod
    def default(cls, ):
        return lambda: Freshness_FreshPass()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_FreshPass(self) -> bool:
        return isinstance(self, Freshness_FreshPass)
    @property
    def is_FreshFail(self) -> bool:
        return isinstance(self, Freshness_FreshFail)
    @property
    def is_FreshBlocked(self) -> bool:
        return isinstance(self, Freshness_FreshBlocked)
    @property
    def is_Stale(self) -> bool:
        return isinstance(self, Freshness_Stale)
    @property
    def is_Missing(self) -> bool:
        return isinstance(self, Freshness_Missing)
    @property
    def is_NotApproved(self) -> bool:
        return isinstance(self, Freshness_NotApproved)
    @property
    def is_Blocked(self) -> bool:
        return isinstance(self, Freshness_Blocked)

class Freshness_FreshPass(Freshness, NamedTuple('FreshPass', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.Freshness.FreshPass'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Freshness_FreshPass)
    def __hash__(self) -> int:
        return super().__hash__()

class Freshness_FreshFail(Freshness, NamedTuple('FreshFail', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.Freshness.FreshFail'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Freshness_FreshFail)
    def __hash__(self) -> int:
        return super().__hash__()

class Freshness_FreshBlocked(Freshness, NamedTuple('FreshBlocked', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.Freshness.FreshBlocked'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Freshness_FreshBlocked)
    def __hash__(self) -> int:
        return super().__hash__()

class Freshness_Stale(Freshness, NamedTuple('Stale', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.Freshness.Stale'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Freshness_Stale)
    def __hash__(self) -> int:
        return super().__hash__()

class Freshness_Missing(Freshness, NamedTuple('Missing', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.Freshness.Missing'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Freshness_Missing)
    def __hash__(self) -> int:
        return super().__hash__()

class Freshness_NotApproved(Freshness, NamedTuple('NotApproved', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.Freshness.NotApproved'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Freshness_NotApproved)
    def __hash__(self) -> int:
        return super().__hash__()

class Freshness_Blocked(Freshness, NamedTuple('Blocked', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.Freshness.Blocked'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Freshness_Blocked)
    def __hash__(self) -> int:
        return super().__hash__()


class Verdict:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [Verdict_Ready(), Verdict_ReadyScoped(), Verdict_Rejected(), Verdict_GateBlocked()]
    @classmethod
    def default(cls, ):
        return lambda: Verdict_Ready()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_Ready(self) -> bool:
        return isinstance(self, Verdict_Ready)
    @property
    def is_ReadyScoped(self) -> bool:
        return isinstance(self, Verdict_ReadyScoped)
    @property
    def is_Rejected(self) -> bool:
        return isinstance(self, Verdict_Rejected)
    @property
    def is_GateBlocked(self) -> bool:
        return isinstance(self, Verdict_GateBlocked)

class Verdict_Ready(Verdict, NamedTuple('Ready', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.Verdict.Ready'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Verdict_Ready)
    def __hash__(self) -> int:
        return super().__hash__()

class Verdict_ReadyScoped(Verdict, NamedTuple('ReadyScoped', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.Verdict.ReadyScoped'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Verdict_ReadyScoped)
    def __hash__(self) -> int:
        return super().__hash__()

class Verdict_Rejected(Verdict, NamedTuple('Rejected', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.Verdict.Rejected'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Verdict_Rejected)
    def __hash__(self) -> int:
        return super().__hash__()

class Verdict_GateBlocked(Verdict, NamedTuple('GateBlocked', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.Verdict.GateBlocked'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Verdict_GateBlocked)
    def __hash__(self) -> int:
        return super().__hash__()


class GateReason:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [GateReason_ReasonWeakenedCheck(), GateReason_ReasonIncomparable(), GateReason_ReasonNoChecks(), GateReason_ReasonMissingInventory(), GateReason_ReasonObligationRemoved(), GateReason_ReasonFreshFail(), GateReason_ReasonNotApproved(), GateReason_ReasonUncoveredChange(), GateReason_ReasonReady(), GateReason_ReasonFreshBlocked(), GateReason_ReasonBlocked(), GateReason_ReasonStale(), GateReason_ReasonMissing()]
    @classmethod
    def default(cls, ):
        return lambda: GateReason_ReasonWeakenedCheck()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_ReasonWeakenedCheck(self) -> bool:
        return isinstance(self, GateReason_ReasonWeakenedCheck)
    @property
    def is_ReasonIncomparable(self) -> bool:
        return isinstance(self, GateReason_ReasonIncomparable)
    @property
    def is_ReasonNoChecks(self) -> bool:
        return isinstance(self, GateReason_ReasonNoChecks)
    @property
    def is_ReasonMissingInventory(self) -> bool:
        return isinstance(self, GateReason_ReasonMissingInventory)
    @property
    def is_ReasonObligationRemoved(self) -> bool:
        return isinstance(self, GateReason_ReasonObligationRemoved)
    @property
    def is_ReasonFreshFail(self) -> bool:
        return isinstance(self, GateReason_ReasonFreshFail)
    @property
    def is_ReasonNotApproved(self) -> bool:
        return isinstance(self, GateReason_ReasonNotApproved)
    @property
    def is_ReasonUncoveredChange(self) -> bool:
        return isinstance(self, GateReason_ReasonUncoveredChange)
    @property
    def is_ReasonReady(self) -> bool:
        return isinstance(self, GateReason_ReasonReady)
    @property
    def is_ReasonFreshBlocked(self) -> bool:
        return isinstance(self, GateReason_ReasonFreshBlocked)
    @property
    def is_ReasonBlocked(self) -> bool:
        return isinstance(self, GateReason_ReasonBlocked)
    @property
    def is_ReasonStale(self) -> bool:
        return isinstance(self, GateReason_ReasonStale)
    @property
    def is_ReasonMissing(self) -> bool:
        return isinstance(self, GateReason_ReasonMissing)

class GateReason_ReasonWeakenedCheck(GateReason, NamedTuple('ReasonWeakenedCheck', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateReason.ReasonWeakenedCheck'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateReason_ReasonWeakenedCheck)
    def __hash__(self) -> int:
        return super().__hash__()

class GateReason_ReasonIncomparable(GateReason, NamedTuple('ReasonIncomparable', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateReason.ReasonIncomparable'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateReason_ReasonIncomparable)
    def __hash__(self) -> int:
        return super().__hash__()

class GateReason_ReasonNoChecks(GateReason, NamedTuple('ReasonNoChecks', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateReason.ReasonNoChecks'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateReason_ReasonNoChecks)
    def __hash__(self) -> int:
        return super().__hash__()

class GateReason_ReasonMissingInventory(GateReason, NamedTuple('ReasonMissingInventory', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateReason.ReasonMissingInventory'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateReason_ReasonMissingInventory)
    def __hash__(self) -> int:
        return super().__hash__()

class GateReason_ReasonObligationRemoved(GateReason, NamedTuple('ReasonObligationRemoved', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateReason.ReasonObligationRemoved'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateReason_ReasonObligationRemoved)
    def __hash__(self) -> int:
        return super().__hash__()

class GateReason_ReasonFreshFail(GateReason, NamedTuple('ReasonFreshFail', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateReason.ReasonFreshFail'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateReason_ReasonFreshFail)
    def __hash__(self) -> int:
        return super().__hash__()

class GateReason_ReasonNotApproved(GateReason, NamedTuple('ReasonNotApproved', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateReason.ReasonNotApproved'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateReason_ReasonNotApproved)
    def __hash__(self) -> int:
        return super().__hash__()

class GateReason_ReasonUncoveredChange(GateReason, NamedTuple('ReasonUncoveredChange', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateReason.ReasonUncoveredChange'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateReason_ReasonUncoveredChange)
    def __hash__(self) -> int:
        return super().__hash__()

class GateReason_ReasonReady(GateReason, NamedTuple('ReasonReady', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateReason.ReasonReady'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateReason_ReasonReady)
    def __hash__(self) -> int:
        return super().__hash__()

class GateReason_ReasonFreshBlocked(GateReason, NamedTuple('ReasonFreshBlocked', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateReason.ReasonFreshBlocked'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateReason_ReasonFreshBlocked)
    def __hash__(self) -> int:
        return super().__hash__()

class GateReason_ReasonBlocked(GateReason, NamedTuple('ReasonBlocked', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateReason.ReasonBlocked'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateReason_ReasonBlocked)
    def __hash__(self) -> int:
        return super().__hash__()

class GateReason_ReasonStale(GateReason, NamedTuple('ReasonStale', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateReason.ReasonStale'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateReason_ReasonStale)
    def __hash__(self) -> int:
        return super().__hash__()

class GateReason_ReasonMissing(GateReason, NamedTuple('ReasonMissing', [])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateReason.ReasonMissing'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateReason_ReasonMissing)
    def __hash__(self) -> int:
        return super().__hash__()


class GateDecision:
    @classmethod
    def default(cls, ):
        return lambda: GateDecision_GateDecision(Verdict.default()(), GateReason.default()())
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_GateDecision(self) -> bool:
        return isinstance(self, GateDecision_GateDecision)

class GateDecision_GateDecision(GateDecision, NamedTuple('GateDecision', [('verdict', Any), ('reason', Any)])):
    def __dafnystr__(self) -> str:
        return f'VKitGate.GateDecision.GateDecision({_dafny.string_of(self.verdict)}, {_dafny.string_of(self.reason)})'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, GateDecision_GateDecision) and self.verdict == __o.verdict and self.reason == __o.reason
    def __hash__(self) -> int:
        return super().__hash__()

