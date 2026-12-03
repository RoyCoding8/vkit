import sys
from typing import Callable, Any, TypeVar, NamedTuple
from math import floor
from itertools import count

import module_ as module_
import _dafny as _dafny
import System_ as System_
import VKitChange as VKitChange
import VKitReceipt as VKitReceipt

# Module: VKitAcceptance

class default__:
    def  __init__(self):
        pass

    @staticmethod
    def RunExitCode(res, state, unfinished):
        source0_ = res
        if True:
            if source0_.is_ResPass:
                return 0
        if True:
            if source0_.is_ResFail:
                return 1
        if True:
            if source0_.is_ResBlocked:
                return 3
        if True:
            if source0_.is_ResOther:
                return 3
        if True:
            source1_ = state
            if True:
                if source1_.is_StateInterrupted:
                    return 3
            if True:
                if source1_.is_StateDone:
                    return 3
            if True:
                return unfinished

    @staticmethod
    def VerdictExitCode(tag):
        source0_ = tag
        if True:
            if source0_.is_TagReady:
                return 0
        if True:
            if source0_.is_TagReadyScoped:
                return 0
        if True:
            if source0_.is_TagRejected:
                return 1
        if True:
            if source0_.is_TagFailed:
                return 1
        if True:
            if source0_.is_TagBlocked:
                return 3
        if True:
            return 3

    @staticmethod
    def FieldStronger(d):
        source0_ = d
        if True:
            if source0_.is_ListFieldDiff:
                d_0_was_ = source0_.was
                d_1_current_ = source0_.current
                return not((d_1_current_).issubset(d_0_was_))
        if True:
            if source0_.is_TimeoutFieldDiff:
                d_2_wasPresent_ = source0_.wasPresent
                d_3_wasVal_ = source0_.wasVal
                d_4_curPresent_ = source0_.curPresent
                d_5_curVal_ = source0_.curVal
                if (not(d_2_wasPresent_)) or (not(d_4_curPresent_)):
                    return True
                elif True:
                    return (d_5_curVal_) < (d_3_wasVal_)
        if True:
            return True

    @staticmethod
    def FieldWeaker(d):
        source0_ = d
        if True:
            if source0_.is_ListFieldDiff:
                d_0_was_ = source0_.was
                d_1_current_ = source0_.current
                return not((d_0_was_).issubset(d_1_current_))
        if True:
            if source0_.is_TimeoutFieldDiff:
                d_2_wasPresent_ = source0_.wasPresent
                d_3_wasVal_ = source0_.wasVal
                d_4_curPresent_ = source0_.curPresent
                d_5_curVal_ = source0_.curVal
                if (not(d_2_wasPresent_)) or (not(d_4_curPresent_)):
                    return True
                elif True:
                    return (d_5_curVal_) > (d_3_wasVal_)
        if True:
            return True

    @staticmethod
    def AnyStronger(diffs):
        if (len(diffs)) == (0):
            return False
        elif True:
            return (default__.FieldStronger((diffs)[0])) or (default__.AnyStronger(_dafny.SeqWithoutIsStrInference((diffs)[1::])))

    @staticmethod
    def AnyWeaker(diffs):
        if (len(diffs)) == (0):
            return False
        elif True:
            return (default__.FieldWeaker((diffs)[0])) or (default__.AnyWeaker(_dafny.SeqWithoutIsStrInference((diffs)[1::])))

    @staticmethod
    def DefChange(hasOldDict, diffs):
        if not(hasOldDict):
            return DefChangeKind_DefIncomparable()
        elif (len(diffs)) == (0):
            return DefChangeKind_DefUnchanged()
        elif True:
            d_0_s_ = default__.AnyStronger(diffs)
            d_1_w_ = default__.AnyWeaker(diffs)
            if (d_0_s_) and (not(d_1_w_)):
                return DefChangeKind_DefStrengthening()
            elif (d_1_w_) and (not(d_0_s_)):
                return DefChangeKind_DefWeakening()
            elif True:
                return DefChangeKind_DefIncomparable()


class RunResult:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [RunResult_ResNone(), RunResult_ResPass(), RunResult_ResFail(), RunResult_ResBlocked(), RunResult_ResOther()]
    @classmethod
    def default(cls, ):
        return lambda: RunResult_ResNone()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_ResNone(self) -> bool:
        return isinstance(self, RunResult_ResNone)
    @property
    def is_ResPass(self) -> bool:
        return isinstance(self, RunResult_ResPass)
    @property
    def is_ResFail(self) -> bool:
        return isinstance(self, RunResult_ResFail)
    @property
    def is_ResBlocked(self) -> bool:
        return isinstance(self, RunResult_ResBlocked)
    @property
    def is_ResOther(self) -> bool:
        return isinstance(self, RunResult_ResOther)

class RunResult_ResNone(RunResult, NamedTuple('ResNone', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.RunResult.ResNone'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, RunResult_ResNone)
    def __hash__(self) -> int:
        return super().__hash__()

class RunResult_ResPass(RunResult, NamedTuple('ResPass', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.RunResult.ResPass'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, RunResult_ResPass)
    def __hash__(self) -> int:
        return super().__hash__()

class RunResult_ResFail(RunResult, NamedTuple('ResFail', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.RunResult.ResFail'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, RunResult_ResFail)
    def __hash__(self) -> int:
        return super().__hash__()

class RunResult_ResBlocked(RunResult, NamedTuple('ResBlocked', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.RunResult.ResBlocked'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, RunResult_ResBlocked)
    def __hash__(self) -> int:
        return super().__hash__()

class RunResult_ResOther(RunResult, NamedTuple('ResOther', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.RunResult.ResOther'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, RunResult_ResOther)
    def __hash__(self) -> int:
        return super().__hash__()


class RunState:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [RunState_StateOther(), RunState_StateInterrupted(), RunState_StateDone()]
    @classmethod
    def default(cls, ):
        return lambda: RunState_StateOther()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_StateOther(self) -> bool:
        return isinstance(self, RunState_StateOther)
    @property
    def is_StateInterrupted(self) -> bool:
        return isinstance(self, RunState_StateInterrupted)
    @property
    def is_StateDone(self) -> bool:
        return isinstance(self, RunState_StateDone)

class RunState_StateOther(RunState, NamedTuple('StateOther', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.RunState.StateOther'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, RunState_StateOther)
    def __hash__(self) -> int:
        return super().__hash__()

class RunState_StateInterrupted(RunState, NamedTuple('StateInterrupted', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.RunState.StateInterrupted'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, RunState_StateInterrupted)
    def __hash__(self) -> int:
        return super().__hash__()

class RunState_StateDone(RunState, NamedTuple('StateDone', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.RunState.StateDone'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, RunState_StateDone)
    def __hash__(self) -> int:
        return super().__hash__()


class VerdictTag:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [VerdictTag_TagReady(), VerdictTag_TagReadyScoped(), VerdictTag_TagRejected(), VerdictTag_TagFailed(), VerdictTag_TagBlocked(), VerdictTag_TagOther()]
    @classmethod
    def default(cls, ):
        return lambda: VerdictTag_TagReady()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_TagReady(self) -> bool:
        return isinstance(self, VerdictTag_TagReady)
    @property
    def is_TagReadyScoped(self) -> bool:
        return isinstance(self, VerdictTag_TagReadyScoped)
    @property
    def is_TagRejected(self) -> bool:
        return isinstance(self, VerdictTag_TagRejected)
    @property
    def is_TagFailed(self) -> bool:
        return isinstance(self, VerdictTag_TagFailed)
    @property
    def is_TagBlocked(self) -> bool:
        return isinstance(self, VerdictTag_TagBlocked)
    @property
    def is_TagOther(self) -> bool:
        return isinstance(self, VerdictTag_TagOther)

class VerdictTag_TagReady(VerdictTag, NamedTuple('TagReady', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.VerdictTag.TagReady'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, VerdictTag_TagReady)
    def __hash__(self) -> int:
        return super().__hash__()

class VerdictTag_TagReadyScoped(VerdictTag, NamedTuple('TagReadyScoped', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.VerdictTag.TagReadyScoped'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, VerdictTag_TagReadyScoped)
    def __hash__(self) -> int:
        return super().__hash__()

class VerdictTag_TagRejected(VerdictTag, NamedTuple('TagRejected', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.VerdictTag.TagRejected'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, VerdictTag_TagRejected)
    def __hash__(self) -> int:
        return super().__hash__()

class VerdictTag_TagFailed(VerdictTag, NamedTuple('TagFailed', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.VerdictTag.TagFailed'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, VerdictTag_TagFailed)
    def __hash__(self) -> int:
        return super().__hash__()

class VerdictTag_TagBlocked(VerdictTag, NamedTuple('TagBlocked', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.VerdictTag.TagBlocked'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, VerdictTag_TagBlocked)
    def __hash__(self) -> int:
        return super().__hash__()

class VerdictTag_TagOther(VerdictTag, NamedTuple('TagOther', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.VerdictTag.TagOther'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, VerdictTag_TagOther)
    def __hash__(self) -> int:
        return super().__hash__()


class DefChangeKind:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [DefChangeKind_DefUnchanged(), DefChangeKind_DefStrengthening(), DefChangeKind_DefWeakening(), DefChangeKind_DefIncomparable()]
    @classmethod
    def default(cls, ):
        return lambda: DefChangeKind_DefUnchanged()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_DefUnchanged(self) -> bool:
        return isinstance(self, DefChangeKind_DefUnchanged)
    @property
    def is_DefStrengthening(self) -> bool:
        return isinstance(self, DefChangeKind_DefStrengthening)
    @property
    def is_DefWeakening(self) -> bool:
        return isinstance(self, DefChangeKind_DefWeakening)
    @property
    def is_DefIncomparable(self) -> bool:
        return isinstance(self, DefChangeKind_DefIncomparable)

class DefChangeKind_DefUnchanged(DefChangeKind, NamedTuple('DefUnchanged', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.DefChangeKind.DefUnchanged'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DefChangeKind_DefUnchanged)
    def __hash__(self) -> int:
        return super().__hash__()

class DefChangeKind_DefStrengthening(DefChangeKind, NamedTuple('DefStrengthening', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.DefChangeKind.DefStrengthening'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DefChangeKind_DefStrengthening)
    def __hash__(self) -> int:
        return super().__hash__()

class DefChangeKind_DefWeakening(DefChangeKind, NamedTuple('DefWeakening', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.DefChangeKind.DefWeakening'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DefChangeKind_DefWeakening)
    def __hash__(self) -> int:
        return super().__hash__()

class DefChangeKind_DefIncomparable(DefChangeKind, NamedTuple('DefIncomparable', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.DefChangeKind.DefIncomparable'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, DefChangeKind_DefIncomparable)
    def __hash__(self) -> int:
        return super().__hash__()


class FieldDiff:
    @classmethod
    def default(cls, ):
        return lambda: FieldDiff_ListFieldDiff(_dafny.Set({}), _dafny.Set({}))
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_ListFieldDiff(self) -> bool:
        return isinstance(self, FieldDiff_ListFieldDiff)
    @property
    def is_TimeoutFieldDiff(self) -> bool:
        return isinstance(self, FieldDiff_TimeoutFieldDiff)
    @property
    def is_OpaqueFieldDiff(self) -> bool:
        return isinstance(self, FieldDiff_OpaqueFieldDiff)

class FieldDiff_ListFieldDiff(FieldDiff, NamedTuple('ListFieldDiff', [('was', Any), ('current', Any)])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.FieldDiff.ListFieldDiff({_dafny.string_of(self.was)}, {_dafny.string_of(self.current)})'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, FieldDiff_ListFieldDiff) and self.was == __o.was and self.current == __o.current
    def __hash__(self) -> int:
        return super().__hash__()

class FieldDiff_TimeoutFieldDiff(FieldDiff, NamedTuple('TimeoutFieldDiff', [('wasPresent', Any), ('wasVal', Any), ('curPresent', Any), ('curVal', Any)])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.FieldDiff.TimeoutFieldDiff({_dafny.string_of(self.wasPresent)}, {_dafny.string_of(self.wasVal)}, {_dafny.string_of(self.curPresent)}, {_dafny.string_of(self.curVal)})'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, FieldDiff_TimeoutFieldDiff) and self.wasPresent == __o.wasPresent and self.wasVal == __o.wasVal and self.curPresent == __o.curPresent and self.curVal == __o.curVal
    def __hash__(self) -> int:
        return super().__hash__()

class FieldDiff_OpaqueFieldDiff(FieldDiff, NamedTuple('OpaqueFieldDiff', [])):
    def __dafnystr__(self) -> str:
        return f'VKitAcceptance.FieldDiff.OpaqueFieldDiff'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, FieldDiff_OpaqueFieldDiff)
    def __hash__(self) -> int:
        return super().__hash__()

