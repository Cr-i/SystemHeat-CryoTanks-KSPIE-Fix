# SystemHeat-CryoTanks-KSPIE-Fix

A pure **ModuleManager** patch pack for **Kerbal Space Program (1.12.x)** that moves **all** cryogenic fuel tanks—including **CryoTanks**, **Near Future**, **Far Future Technologies**, **USI**, **InterstellarFuelSwitch (IFS)**, and **KSP Interstellar Extended (KSPIE)** tanks—onto **SystemHeat** radiator-loop cooling, fixing high-timewarp `ElectricCharge` boiloff bugs and KSPIE/IFS incompatibilities.

> **AI Disclosure / Yapay Zeka Bildirimi**
> This patch pack, its validation script, and this documentation were developed and verified with the assistance of AI (Google Antigravity / Gemini), using static inspection of KSP mod configs, `ModuleManager.ConfigCache`, and IL inspection of `SystemHeat.dll`, `DynamicBatteryStorage.dll`, `InterstellarFuelSwitch.dll`, and `Interstellar.dll`.

---

## Why This Mod Exists

When running **CryoTanks** alongside **KSP Interstellar Extended (KSPIE)** and **InterstellarFuelSwitch (IFS)** in KSP:

1. **High-timewarp `ElectricCharge` boiloff bug:** At `10,000×`–`100,000×` timewarp, stock KSP's coarse physics timesteps combined with KSPIE's `FNSolarPanelWasteHeatModule` / `Megajoules` resource manager can cause `ElectricCharge` to flicker to `0` even with ample solar panels, batteries, and `DynamicBatteryStorage`. Both `ModuleCryoTank` and KSPIE's `ModuleStorageCryostat` read this as a power outage and rapidly boil off cryogenic fuels (such as `LqdHydrogen`).
2. **Official `SystemHeat-CryoTanks` breaks under KSPIE + IFS:** Switching to Nertea/KSPModStewards' `SystemHeat-CryoTanks` (`SystemHeatBoiloff`) solves the EC dependency for vanilla CryoTanks, **but creates multiple severe bugs when KSPIE and IFS are installed** (detailed below).

This mod resolves all of them in a single, CKAN-safe, pure-`.cfg` patch pack with **zero compiled DLLs**.

---

## What It Fixes

### 1. Converts CryoTanks EC Cooling to SystemHeat Radiator Loops (`01_SystemHeatCryoTanks_Base.cfg`)
- Converts `ModuleCryoTank` parts (`CryoTanks`, `FarFutureTechnologies`, `NearFuture*`, `Mk2/Mk3 Expansion`, `ReStockPlus`, `StationPartsExpansionRedux`, `UmbraSpaceIndustries`, `WarpPlugin`) to `ModuleSystemHeat` (`moduleID = tank`) + `ModuleSystemHeatCryoTank` (`CoolingHeatCost = CoolingCost * 10 / 3` kW per 1,000 units).
- **Works both standalone and alongside CKAN's official `SystemHeat-CryoTanks` (`SystemHeatBoiloff`)** without creating duplicate modules or CKAN `FileExistsKraken` conflicts.
- Because `ModuleSystemHeatCryoTank` draws `0 EC` directly (and `ModuleSystemHeatRadiator` does not shut down on transient EC drops), tanks are insulated from the high-warp EC=0 boiloff bug.

### 2. Fixes KSPIE's 13 Missing `CryocoolerTemperature` Entries (`02_KSPIE_CryoTank_Temps.cfg`)
- KSPIE's `WarpPlugin/Patches/B9PartSwitch/CryoTanksFuelTankSwitcher.cfg` injects **13 additional cryogenic fuels** into `ModuleCryoTank` (`LqdHelium`, `LqdTritium`, `LqdNeon`, `LqdNitrogen`, `LqdCO`, `LqdArgon`, `LqdOxygen`, `LqdKrypton`, `Methane`, `LqdXenon`, `LqdCO2`, `LqdAmmonia`, `HTP`).
- Official `SystemHeat-CryoTanks` only defines `CryocoolerTemperature` for 4 fuels (`LqdHydrogen`, `LqdMethane`, `LqdHe3`, `LqdDeuterium`). Any fuel without `CryocoolerTemperature` defaults to **`0 K`**, which is always below `SpaceTemperature (2.7 K)`—causing **permanent, unstoppable boiloff even with infinite radiators** (while dumping heat at SystemHeat's `2000 K` fallback).
- Assigns balanced `CryocoolerTemperature` tiers across all cryogenic fuels:
  - **300 K (Ultra-cryo):** `LqdHydrogen`, `LqdDeuterium`, `LqdTritium`, `LqdHelium`, `LqdNeon`, `SolidHydrogen`, `DiatomicMetastableHelium`, `FusionPellets`
  - **350 K (Mid-cryo & He-3):** `LqdHe3`, `LqdNitrogen`, `LqdNitrogen15`, `LqdCO`, `LqdArgon`, `LqdOxygen`, `LqdOxygen18`, `LqdFluorine`, `AluLOx`
  - **400 K (High-cryo):** `LqdMethane`, `Methane`, `LqdKrypton`, `LqdXenon`, `Diborane`, `LqdCO2`, `LqdAmmonia`, `HTP`
- Also normalizes `LqdHe3` (`0.22`) and `LqdDeuterium` (`0.25`) `CoolingHeatCost` so coexisting with official `SystemHeat-CryoTanks` + KSPIE never leaves duplicate `CoolingHeatCost` keys.

### 3. Fixes Silent Uncooled Non-ZBO Tank Trap (`02_KSPIE_CryoTank_Temps.cfg`)
- Non-ZBO tanks (such as `NearFutureExploration` probe tanks like `nfex-fueltank-stack-tiny-1`, `NearFutureLaunchVehicles`, `USI`, `Mk2/Mk3` tanks) default to `CoolingEnabled = False`, causing silent boiloff when switched to `LqdHydrogen` or `LqdMethane` unless manually enabled on every tank.
- Defaults `CoolingEnabled = True` on `ModuleSystemHeatCryoTank`. Tanks holding non-cryogenic fuels (`LiquidFuel`/`Oxidizer`, `MonoPropellant`, `XenonGas`, etc.) still automatically disable `ModuleSystemHeatCryoTank` and `ModuleSystemHeat` with zero heat load and no UI clutter. You can still disable cooling manually on expendable booster stages.

### 4. Unifies All IFS & KSPIE Cryostat Tanks onto SystemHeat (`03_IFS_Cryostat_To_SystemHeat.cfg`)
- In a KSPIE + IFS install, stock `Squad` tanks, `InterstellarFuelSwitch`, `ReStockPlus`, `SpaceY`, `Mk2/Mk3 Expansion`, `ModularRocketSystems`, `PlanetaryBaseInc`, `InterstellarTechnologies`, and `WarpPlugin` tanks use `ModuleStorageCryostat`, `IFSCryostat`, or legacy `FNModuleCryostat` instead of `ModuleCryoTank`.
- Official `SystemHeat-CryoTanks` ignores all of them—leaving two incompatible boiloff systems and keeping stock/IFS tanks vulnerable to the high-warp EC bug.
- Replaces all `ModuleStorageCryostat`, `IFSCryostat`, and `FNModuleCryostat` modules with unified `ModuleSystemHeat` + `ModuleSystemHeatCryoTank` modules:
  - Only adds `BOILOFFCONFIG` entries for genuine cryogenic fuels (`boilOffTemp < 260 K`) that already existed on each part.
  - Excludes room-temperature liquids (`LiquidFuel`, `Oxidizer`, `Water`, `LqdWater`, `HeavyWater`, `Kerosene`, `Hydrazine`, `Hexaborane`).
  - **Prevents `NullReferenceException` crash from upstream IFS typo `AluminiumLOX`:** `ifsWetCrewCabin16` and `ifsWetCrewCabin32` reference `AluminiumLOX`, which is not a valid `RESOURCE_DEFINITION` (the real resource is `AluLOx`). Because `ModuleSystemHeatCryoTank.IsPartResourcePresent()` does not null-check `GetDefinition()`, skipping `AluminiumLOX` prevents per-frame NREs.
  - **Fixes upstream IFS `LqdArgon` swapped-field bug:** `IntegrationLiquidFuelOxidizer.cfg` swaps `boilOffRate` and `powerReqKW` for `LqdArgon` on LFO tanks (producing extreme boiloff rates up to `2160 %/hr`). Replacing `ModuleStorageCryostat` fixes `LqdArgon` to standard `0.02 %/hr` and `0.0667 kW/1000u` at `350 K`.
  - Grants dedicated IFS cryogenic tanks (`CDT*`, `CT250*`, `IST250*`, `ifsBigSphereTank`, `InterstellarSphereTank`, `kspiSphericalTank*`, `KspiInflatableLiquidTank`, `IfsWrapper*`, etc.) ZBO cooling efficiency matching CryoTanks ZBO (`0.1667 kW/1000u` for LH2, `0.0667 kW/1000u` for LqdMethane).

### 5. Prevents `volume = 0` Division-by-Zero (`NaN`) in `HeatLoop` (`04_SystemHeat_VolumeClamp.cfg`)
- Dynamic-mass IFS tanks (`CDT2001`–`CDT2505`, `IfsWrapper*`) define `mass = 0` in their part configs. Computing `volume = mass * 0.5` yields `volume = 0`, which causes division by zero (`NaN` loop temperature) in `SystemHeat`'s `HeatLoop.SimulateIteration()`.
- Clamps zero-mass tank loops (`volume < 0.001`) to `0.5 m³` and ultra-light probe tanks (`volume < 0.05`) to `0.05 m³`.

### 6. Adds Native SystemHeat Support to All 43 KSPIE (`WarpPlugin`) Radiators (`05_KSPIE_Radiators_SystemHeat.cfg`)
- Previously, all 43 KSPIE radiators (`FlatFNRadiator` / `StackFNRadiator` + `ModuleActiveRadiator`—graphene blankets, titanium fins, conformal/folding/microchannel/wrap-around KSPIE radiators) only cooled KSPIE's `WasteHeat` system and could **not** cool SystemHeat loops.
- Converts each KSPIE radiator's `ModuleActiveRadiator` to `ModuleSystemHeatRadiator` and adds `ModuleSystemHeat` (`moduleID = default`, `ignoreTemperature = true`) with a balanced `0 K → 1000 K` linear curve calibrated at `2.5 kW/m²` (`0.75 kW/m²` at `300 K`) from each part's `radiatorArea`—matching Squad & Heat Control scaling while keeping `FlatFNRadiator`/`StackFNRadiator` completely intact so KSPIE `WasteHeat` still works.

### 7. Fixes High-Timewarp Solar Panel `ElectricCharge` Blackouts (`06_KSPIE_SolarPanel_EC_Fix.cfg`)
- KSPIE's `WarpPlugin/Patches/SolarPanels.cfg` injects `FNSolarPanelWasteHeatModule` and a `0.001` `Megajoules` buffer into every standard `ModuleDeployableSolarPanel`.
- At runtime, `FNSolarPanelWasteHeatModule` forcibly zeroes out stock solar `ElectricCharge` output (`_outputResource.rate = 0`), adds competing `ElectricCharge` `ResourceBuffers`, and routes all solar generation through KSPIE's `Megajoules` `ResourceManager`. Under high timewarp (`1,000×`–`100,000×`), this conflicts with `DynamicBatteryStorage` and analytic sun tracking—causing vessels in continuous full sunlight with ample panels and batteries (such as SCANsat mapping satellites) to drop to `0 EC` and shut down scanners/systems.
- Removes `FNSolarPanelWasteHeatModule` (and its dummy `0.001 Megajoules` resource where unused) from all standard `ElectricCharge` solar panels (Squad, ReStock, Near Future Solar, etc.), restoring native stock + `DynamicBatteryStorage` power delivery while leaving all native KSPIE beamed-power/photovoltaic receivers (`MicrowavePowerReceiverPanel`, `MicrowavePowerReceiverDish`, `PhotovoltaicPowerReceiverPanel`, `Megajoules`-output receivers) and `largeSolarPanel`'s optional `SolarBeamedPowerReceiver` completely intact.

### 8. Deterministic Cross-OS ModuleManager Execution Order
- Uses explicit ordered `:LAST[SystemHeatCryoKSPIE_01]` through `:LAST[SystemHeatCryoKSPIE_06]` passes (which ModuleManager sorts via `SortedDictionary`), guaranteeing deterministic execution after all `:BEFORE`/`:FOR`/`:AFTER` passes (including `WarpPlugin`, `InterstellarFuelSwitch`, `zzz_CryoTanks`, and official `SystemHeatBoiloff`) on Linux, macOS, and Windows regardless of filesystem `readdir` order.

---

## Companion Runtime Bugfix Plugin (Highly Recommended)

For fixing upstream `SystemHeat.dll` v0.9.1 C# runtime bugs—including **`#179` (`300.0004 K / Uncooled` float32 stall)**, **`#186` (VAB `Infinity%` radiator efficiency)**, **`#176` (foldable radiators at `0 kW` when `ForceStockRadiatorLogic = false`)**, **IFS in-flight fuel switching sync**, and the **`W` → `kW` UI unit typo**—install the companion Harmony plugin:

👉 **[`Cr-i/SystemHeat-Fixes`](https://github.com/Cr-i/SystemHeat-Fixes)**

---

## Requirements

- **Kerbal Space Program** `1.12.x` (compatible with `1.11+`)
- **ModuleManager** (`4.2.x`)
- **SystemHeat** (`0.9.x` recommended)
- **CommunityResourcePack**
- At least one of: **CryoTanks**, **InterstellarFuelSwitch**, or **KSP Interstellar Extended (`WarpPlugin`)**
- Recommended: **Heat Control** (for a wider range of SystemHeat-compatible radiators)

*(You do **not** need to install CKAN's `SystemHeat-CryoTanks` separately, though having it installed is also safe and supported.)*

---

## Installation

> **Warning for Ongoing Saves:** Converting tanks from `ElectricCharge` to `SystemHeat` changes how active cooling works. Any cryogenic vessel already in flight **without SystemHeat-compatible radiators** will immediately begin boiling off after installation.

1. Close KSP.
2. Copy the `GameData/SystemHeatCryoKSPIE` folder into your KSP installation's `GameData/` directory:
   ```text
   <KSP>/GameData/SystemHeatCryoKSPIE/
   ├── Patches/
   │   ├── 01_SystemHeatCryoTanks_Base.cfg
   │   ├── 02_KSPIE_CryoTank_Temps.cfg
   │   ├── 03_IFS_Cryostat_To_SystemHeat.cfg
   │   ├── 04_SystemHeat_VolumeClamp.cfg
   │   ├── 05_KSPIE_Radiators_SystemHeat.cfg
   │   └── 06_KSPIE_SolarPanel_EC_Fix.cfg
   └── Versioning/
       └── SystemHeatCryoKSPIE.version
   ```
3. Launch KSP. ModuleManager will automatically rebuild `ModuleManager.ConfigCache`.

---

## Important Gameplay & Design Notes

1. **All radiator ecosystems now work with SystemHeat (`Squad` stock, `Heat Control`, `Mk2 Expansion`, AND `KSPIE` `WarpPlugin`):**
   - `05_KSPIE_Radiators_SystemHeat.cfg` patches all 43 KSPIE radiators to support SystemHeat alongside KSPIE's `WasteHeat` system.
   - Note that the 2 KSPIE radiators without `ModuleDeployableRadiator` (`KspiCloverRadiator`, `UmbrellaRadiatorGE1600`) toggle SystemHeat cooling via their standard **Activate/Shutdown Radiator** button in the Part Action Window.
2. **Size radiators for `300 K` (not their `400 K` / `1000 K` max rating):**
   - SystemHeat radiator curves scale linearly with loop temperature:
     - Stock radiators rated at `400 K` output **75%** of max power at `300 K` (e.g., `radPanelSm`: `1.875 kW`, `radPanelEdge`: `4.69 kW`, `foldingRadSmall`: `9.38 kW`, `foldingRadMed`: `37.5 kW`).
     - `Heat Control` high-temp radiators rated at `1000 K` output **30%** of max power at `300 K`.
   - Always check the **SystemHeat VAB overlay/window** to confirm net loop flux is negative (green) on the cryo tank's loop.
3. **Keep `300 K` (`LqdHydrogen`) tanks on a separate SystemHeat loop from hotter systems:**
   - Do not share a loop between `300 K` LH2 tanks and `400 K` Methane tanks, `800 K+` nuclear reactors, or ISRU converters—SystemHeat averages/raises loop nominal temperature above `300 K`, which will boil off the LH2 tank.
4. **Known upstream `SystemHeat` v0.9.1 quirk (`#179`: stuck at `300 K / Uncooled`):**
   - **Recommended permanent fix:** Install [`Cr-i/SystemHeat-Fixes`](https://github.com/Cr-i/SystemHeat-Fixes), which fixes `#179`, `#186`, `#176`, IFS in-flight switching sync, and the `W` → `kW` UI unit typo at runtime via Harmony.
   - **Without `SystemHeat-Fixes`:** If a `300 K` loop stalls at `~300.0004 K`, briefly warp to `50×`–`1000×` or click **Disable Cooling → wait 1 s → Enable Cooling** in space.
5. **SystemHeat UI unit typo:** SystemHeat's `en-us.cfg` displays cryogenic tank cooling cost with a `"W"` label, though the internal value is actually **kW** (matching the VAB SystemHeat loop panel).
6. **IFS in-flight fuel switching:** `ModuleSystemHeatCryoTank` scans tank resources on flight load (`Start()`). If you switch an IFS tank's propellant type *in flight*, reload/quickload the vessel once so the new resource's cooling load is registered.

---

## Validation

A standalone Python validator & ModuleManager simulator is included in [`tools/validate_patches.py`](tools/validate_patches.py):

```bash
python3 tools/validate_patches.py "/path/to/KSP/GameData/ModuleManager.ConfigCache"
```

Tested against a full 2,266-part modded install (SystemHeat `0.9.1`, CryoTanks `1.6.7`, KSPIE `1.29.6`, IFS `3.30.0`, Near Future Suite, Far Future Technologies, Heat Control, USI, SpaceY, ReStockPlus, Mk2/Mk3 Expansion):
- **269 / 269** cryogenic parts unified onto `ModuleSystemHeatCryoTank` (`88` CryoTanks + `177` IFS/KSPIE `ModuleStorageCryostat` + `4` KSPIE `FNModuleCryostat`)
- **69 / 69** radiators enabled for SystemHeat (`26` Squad/HeatControl/Mk2X + `43` KSPIE `WarpPlugin` radiators)
- **50 / 50** standard `ElectricCharge` solar panels restored to native stock + `DynamicBatteryStorage` output (**0** leftover `FNSolarPanelWasteHeatModule` conflicts, **11** native KSPIE beamed-power/`Megajoules` solar receivers preserved untouched)
- **0** leftover EC-based boiloff/cryostat modules
- **0** missing `RESOURCE_DEFINITION`s, **0** `0 K` cryocooler temperatures, **0** `volume < 0.05` loop volumes, **0** duplicate modules/keys
- Verified in both **Standalone** mode and **Coexistence** mode (with official CKAN `SystemHeat-CryoTanks` installed).

---

## Türkçe Özet

Bu mod, **Kerbal Space Program (1.12.x)** oyununda **CryoTanks + SystemHeat + KSPIE (`WarpPlugin`) + InterstellarFuelSwitch (IFS)** birlikte kullanıldığında yaşanan yüksek zaman hızlandırması (`10.000×`+) elektrik kesintisi / hidrojen buharlaşması (boiloff) bugını çözmek için hazırlanmış saf **ModuleManager (`.cfg`)** yama paketidir:

- Tüm kriyojenik tankları (CryoTanks, Near Future, FFT, USI, stok Squad tankları, IFS ve KSPIE dahil **tüm** kriyo tankları) elektrik tüketimi yerine **SystemHeat radyatör döngüsüne** geçirir.
- Resmi `SystemHeat-CryoTanks` yamasının KSPIE ile birlikte yarattığı **13 eksik yakıt `0 K` durdurulamaz buharlaşma bugını**, IFS sıfır kütleli tanklardaki **`volume = 0` (`NaN`)** hatasını, `ifsWetCrewCabin16/32`'deki **`AluminiumLOX` `NullReferenceException`** hatasını, IFS'nin stok tanklardaki **`LqdArgon` ters parametre** bugını ve ZBO olmayan küçük tankların (`nfex-fueltank-stack-tiny-1` vb.) varsayılan olarak soğutmasız kalması tuzağını düzeltir.
- **43 KSPIE (`WarpPlugin`) radyatörünün tamamına** `ModuleSystemHeatRadiator` desteği ekleyerek KSPIE radyatörlerinin de SystemHeat döngülerini soğutabilmesini sağlar (KSPIE'nin kendi `WasteHeat` sistemi bozulmadan çalışmaya devam eder).
- KSPIE'nin standart `ElectricCharge` güneş panellerine enjekte ettiği **`FNSolarPanelWasteHeatModule`** çakışmasını kaldırarak yüksek zaman hızlandırmasında (ör. SCANsat uydularında) güneş altında elektriğin `0`'a düşmesi sorununu kalıcı olarak giderir (KSPIE'nin yerel ışın-güç / `Megajoules` alıcı panellerine dokunmaz).
- **Kurulum:** `GameData/SystemHeatCryoKSPIE` klasörünü KSP `GameData` içine kopyalayıp oyunu yeniden başlatın. `SystemHeat.dll`'in kendi C# bugları (`#179` 300K takılması, `#186` Infinity%, `#176`, IFS uçuş içi senkronizasyon, `W`→`kW`) için eşlik eden [`Cr-i/SystemHeat-Fixes`](https://github.com/Cr-i/SystemHeat-Fixes) Harmony eklentisiyle birlikte kullanmanız önerilir.
- **Yapay Zeka Bildirimi:** Bu yama paketi, doğrulama scripti ve dokümantasyon; mod konfigürasyonları, `ModuleManager.ConfigCache` ve mod DLL'lerinin IL analizi yapılarak yapay zeka (Google Antigravity / Gemini) desteğiyle geliştirilmiştir.

---

## Credits & License

- Released under the **MIT License** (see [`LICENSE`](LICENSE)).
- `01_SystemHeatCryoTanks_Base.cfg` is adapted from `KSPModStewards/SystemHeat`'s MIT-licensed `Extras/SystemHeatBoiloff/CryoTanks/CryoTanksSystemHeat.cfg` (originally authored by **Chris Adderley / Nertea**, maintained by **KSPModStewards**).
