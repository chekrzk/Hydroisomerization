# Жидкофазная диффузия V1

## Принятая модель

Для текущего газожидкостного эксперимента гранула в V1 считается заполненной
углеводородной жидкостью. Газовая формула Кнудсена по умолчанию не используется.

Объёмный коэффициент при температуре расчёта масштабируется относительно
литературной точки:

\[
D_{i,L}(T)=D_{i,ref}\frac{T}{T_{ref}}\frac{\mu_{ref}}{\mu(T)}.
\]

Эффективный коэффициент гранулы:

\[
D_{eff,i}=\frac{\varepsilon_p}{\tau}D_{i,L}(T).
\]

Вязкость n-гексадекана интерполируется линейно по `ln(mu)` между
экспериментальными точками около 3 MPa. Экстраполяция за пределы таблицы
запрещена валидатором.

## Источники

- Matthews M. A., Rodden J. B., Akgerman A. High-temperature diffusion of
  hydrogen, carbon monoxide, and carbon dioxide in liquid n-heptane,
  n-dodecane, and n-hexadecane. *J. Chem. Eng. Data* 32 (1987) 319-322.
  DOI: 10.1021/je00049a012.
- Matthews M. A., Akgerman A. Diffusion coefficients for binary alkane
  mixtures to 573 K and 3.5 MPa. *AIChE Journal* 33 (1987) 881-885.
  DOI: 10.1002/aic.690330602.
- Sanchez-Vicente Y. et al. Viscosities of liquid hexadecane at temperatures
  between 323 K and 673 K and pressures up to 4 MPa. *J. Chem. Eng. Data* 64
  (2019) 706-712. DOI: 10.1021/acs.jced.8b00930. Численные точки взяты из
  NIST ThermoML.

## Ограничения

- Для H2 использовано измеренное значение в жидком n-C16. Для lumped
  углеводородов без прямых измерений используются явно помеченные оценки по
  данным C8-C12.
- Стеснённая и конфигурационная диффузия в кристаллических каналах SAPO-11
  относится к будущей multiscale V6 и здесь не разрешена отдельно.
- Растворимость H2, газожидкостное равновесие и насыщение пор пока не решаются.
- Кинетические параметры статьи являются apparent и были найдены по мольным
  долям потока. Поэтому совместный расчёт `apparent kinetics + explicit
  diffusion` остаётся демонстрационным до получения intrinsic kinetics.
- `conversion.csv` характеризует среднее истощение C16 внутри гранулы при
  фиксированной внешней границе, а не конверсию на выходе лабораторного
  реактора.
