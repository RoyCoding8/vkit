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

# Module: VKitBudgets

class default__:
    def  __init__(self):
        pass

    @staticmethod
    def Worse(better, value, bound):
        source0_ = better
        if True:
            if source0_.is_Lower:
                return (value) > (bound)
        if True:
            return (value) < (bound)

    @staticmethod
    def AbsReal(x):
        if (x) < (_dafny.BigRational('0e0')):
            return (_dafny.BigRational('0e0')) - (x)
        elif True:
            return x

    @staticmethod
    def CheckLimit(better, value, valueFinite, limit, limitFinite):
        return ((valueFinite) and (limitFinite)) and (not(default__.Worse(better, value, limit)))

    @staticmethod
    def CheckRegression(better, value, valueFinite, base, baseFinite, maxRegressionPct, maxPctFinite):
        if ((not(valueFinite)) or (not(baseFinite))) or (not(maxPctFinite)):
            return False
        elif (base) == (_dafny.BigRational('0e0')):
            if (value) == (_dafny.BigRational('0e0')):
                return (_dafny.BigRational('0e0')) <= (maxRegressionPct)
            elif default__.Worse(better, value, _dafny.BigRational('0e0')):
                return False
            elif True:
                return True
        elif True:
            d_0_change_ = (((value) - (base)) / (default__.AbsReal(base))) * (_dafny.BigRational('1e2'))
            def lambda0_():
                source0_ = better
                if True:
                    if source0_.is_Lower:
                        return d_0_change_
                if True:
                    return (_dafny.BigRational('0e0')) - (d_0_change_)

            d_1_regression_ = lambda0_()
            return (d_1_regression_) <= (maxRegressionPct)


class Better:
    @_dafny.classproperty
    def AllSingletonConstructors(cls):
        return [Better_Lower(), Better_Higher()]
    @classmethod
    def default(cls, ):
        return lambda: Better_Lower()
    def __ne__(self, __o: object) -> bool:
        return not self.__eq__(__o)
    @property
    def is_Lower(self) -> bool:
        return isinstance(self, Better_Lower)
    @property
    def is_Higher(self) -> bool:
        return isinstance(self, Better_Higher)

class Better_Lower(Better, NamedTuple('Lower', [])):
    def __dafnystr__(self) -> str:
        return f'VKitBudgets.Better.Lower'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Better_Lower)
    def __hash__(self) -> int:
        return super().__hash__()

class Better_Higher(Better, NamedTuple('Higher', [])):
    def __dafnystr__(self) -> str:
        return f'VKitBudgets.Better.Higher'
    def __eq__(self, __o: object) -> bool:
        return isinstance(__o, Better_Higher)
    def __hash__(self) -> int:
        return super().__hash__()

