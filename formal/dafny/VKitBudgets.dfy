module VKitBudgets {
  datatype Better = Lower | Higher

  function Worse(better: Better, value: real, bound: real): bool {
    match better
    case Lower => value > bound
    case Higher => value < bound
  }

  function AbsReal(x: real): real
    ensures AbsReal(x) >= 0.0
    ensures x != 0.0 ==> AbsReal(x) > 0.0
  {
    if x < 0.0 then -x else x
  }

  function CheckLimit(
    better: Better,
    value: real,
    valueFinite: bool,
    limit: real,
    limitFinite: bool
  ): bool
    ensures (!valueFinite || !limitFinite) ==>
      !CheckLimit(better, value, valueFinite, limit, limitFinite)
    ensures (valueFinite && limitFinite) ==>
      (CheckLimit(better, value, valueFinite, limit, limitFinite) <==> !Worse(better, value, limit))
  {
    valueFinite && limitFinite && !Worse(better, value, limit)
  }

  function CheckRegression(
    better: Better,
    value: real,
    valueFinite: bool,
    base: real,
    baseFinite: bool,
    maxRegressionPct: real,
    maxPctFinite: bool
  ): bool
    ensures (!valueFinite || !baseFinite || !maxPctFinite) ==>
      !CheckRegression(better, value, valueFinite, base, baseFinite, maxRegressionPct, maxPctFinite)
    ensures (valueFinite && baseFinite && maxPctFinite && base == 0.0 && Worse(better, value, 0.0)) ==>
      !CheckRegression(better, value, valueFinite, base, baseFinite, maxRegressionPct, maxPctFinite)
    ensures (valueFinite && baseFinite && maxPctFinite && !Worse(better, value, base) && maxRegressionPct >= 0.0) ==>
      CheckRegression(better, value, valueFinite, base, baseFinite, maxRegressionPct, maxPctFinite)
  {
    if !valueFinite || !baseFinite || !maxPctFinite then
      false
    else if base == 0.0 then
      if value == 0.0 then
        0.0 <= maxRegressionPct
      else if Worse(better, value, 0.0) then
        false
      else
        true
    else
      var change := ((value - base) / AbsReal(base)) * 100.0;
      var regression := match better case Lower => change case Higher => -change;
      regression <= maxRegressionPct
  }
}
