# BloodCode+

Лёгкий, независимый и **100% совместимый с upstream** набор хирургических патчей для компилятора языка программирования **Blood** (`anomalyco/blood`, базовая версия `v0.0.28`).

- **Никакого кастомного синтаксиса:** любой код, написанный под `BloodCode+`, остаётся валидным официальным Blood.
- **Никаких поломок форматов `store_v2` / `ir`:** патчи изолированы по директориям `compiler/` и легко переносятся на новые релизы.
- **Не ломает системный `blood`:** ставится рядом в отдельную папку (`~/.blood-code-plus`) и включается через `BLOOD_HOME`.

---

## Что входит в `patches/` (5 независимых патчей, ~48 КБ)

| Патч | Область компилятора | Что улучшает | Измеренный эффект |
|---|---|---|---|
| `0001-resolve-near_bound-...patch` | `compiler/resolve/` | Добавляет fuzzy/prefix/сокращённый поиск в `did you mean` при `unbound_name` внутри того же модуля | `std.time.secs` / `scnds` / `std.f64.power` / `std.bytes.find_by`: **4/4** `NO HINT -> точная подсказка` |
| `0002-lint-fix-ungate-...patch` | `compiler/lint/` | Включает overlay-верифицированный автофикс `blood lint --fix` для read-borrow `needless_clone` | Автоматически убирает лишний `.clone()` у параметров с проверкой компилятором |
| `0003-drive-verdicts-...patch` | `compiler/drive/test_run/` | Включает изолированный кеш вердиктов тестов для `--engine vm` | Повторный `blood test --engine vm`: **38–40× быстрее** (3658 -> 96 мс), правка 1 строки: **10.4× быстрее** |
| `0004-emit-fp-add-opt-in-...patch` | `compiler/emit/` + `compiler/drive/env_knobs.blood` | Добавляет opt-in `BLOOD_FP_CONTRACT=fast\|reassoc` для аппаратных FMA и AVX2 FP-векторизации (по умолчанию `off` — строгий IEEE-754) | N-Body: **−16.1%** (45 FMA, 5% от Rust); векторный поиск на чистом Blood: **−32.6%** (12 AVX2 `%ymm` FMA) |
| `0005-own-diag-emit-explicit-...patch` | `compiler/own/` | Точная диагностика `LinearCopy` при попытке дублировать `linear`-значение (`.to_owned()`/`.clone()`) вместо ложного совета про `<T: std.Clone>` | Убирает зацикливание ИИ-агентов и разработчиков на линейных типах |

---

## Быстрая установка (1 команда)

Требования: `git`, установленный официальный `blood` (`v0.0.28`, нужен для первичной сборки) и `clang 16+` + `lld`.

```bash
git clone https://github.com/DENX380/BloodCode-plus.git
cd BloodCode-plus
./install.sh
source ~/.blood-code-plus/activate.sh
blood --version
```

### Полезные опции `./install.sh`

```bash
# Применить только выбранные патчи (например, ускорение VM-тестов + FMA)
./install.sh --only 0003,0004

# Проверить, что патчи чисто ложатся на новый тег Blood, без сборки
./install.sh --tag v0.0.29 --dry-run

# Собрать на новом релизе Blood в свою папку
./install.sh --tag v0.0.29 --out ~/my-blood-plus

# Сборка из уже скачанного локального клона anomalyco/blood (без сети)
./install.sh --source /path/to/blood --tag v0.0.28
```

---

## Ручное применение (без скрипта, 4 команды)

Если нужны только сами `.patch`-файлы:

```bash
# 1. Склонировать официальный Blood нужной версии
git clone --depth 1 --branch v0.0.28 https://github.com/anomalyco/blood.git
cd blood

# 2. Наложить все 5 патчей (или любой один из них)
git am --3way /путь/к/BloodCode+/patches/*.patch

# 3. Собрать пропатченный компилятор и его std-store
mkdir -p ../blood-code-plus/bin
blood build --release blood.drive.main -o ../blood-code-plus/blood-custom
ln -sf ../blood-custom ../blood-code-plus/bin/blood
../blood-code-plus/blood-custom build --std-store ../blood-code-plus/std-store
ln -s "$(dirname "$(readlink -f "$(command -v blood)")")/share" ../blood-code-plus/share

# 4. Включить в текущей сессии терминала
export BLOOD_HOME="$PWD/../blood-code-plus"
export PATH="$BLOOD_HOME/bin:$PATH"
blood --version
```

---

## Использование режима FMA / AVX2 (Патч 0004)

По умолчанию `BloodCode+` сохраняет строгую детерминированную IEEE-754 арифметику (`BLOOD_FP_CONTRACT=off`).  
Для числовых, ML и научных `--release`-сборок можно включить аппаратное ускорение:

```bash
# Аппаратные FMA-инструкции (сохраняет семантику NaN/Inf)
BLOOD_FP_CONTRACT=fast blood build --release -o my_app

# FMA + переассоциация для полной AVX2/NEON-векторизации сумм и скалярных произведений
BLOOD_FP_CONTRACT=reassoc blood build --release -o my_app
```

Кеш объектных файлов автоматически изолирован между `off`, `fast` и `reassoc`.

---

## Откат / удаление

Системный `blood` не изменяется. Чтобы вернуться на официальную сборку, достаточно открыть новый терминал (или сделать `unset BLOOD_HOME`) и при желании удалить `~/.blood-code-plus`.
