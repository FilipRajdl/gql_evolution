# 2. projektový den – vrstva služeb (gql_social / Feeds)

Délka ukázky: zhruba 5–7 minut. Všechny příkazy se spouštějí v terminálu VS Code v kořeni projektu, se zapnutým `.venv`.

---

## 0. Příprava (před prezentací, ne před komisí)

```powershell
cd C:\Users\rajdl\Plocha\KB\gql_evolution
.\.venv\Scripts\Activate.ps1
```

Na začátku řádku musí být vidět `(.venv)`. Pokud PowerShell aktivaci odmítne kvůli „execution policy“:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Zkontroluj, že běží Docker s PostgreSQL (kontejner `stefek-postgres_gql-1` na portu 5432):

```powershell
docker ps
```

Zkušební průchod testů:

```powershell
pytest tests/services -k feed -o addopts=""
```

Má skončit `38 passed`.

---

## 1. Úvod – co je vrstva služeb (cca 1 min)

**Říct:**
> Navazuji na databázovou vrstvu z 1. projektového dne. Architektura projektu je
> `GQL resolver → Service → DataLoader → DB model`. Dnes ukazuji prostřední vrstvu: **DataLoadery a Services**.
> Service je místo, kde je **business logika a autorizace**. GraphQL resolver pak jen zavolá službu
> a nemusí řešit, kdo smí co dělat.

**Ukázat soubory:**

| Soubor | Co v něm je |
|---|---|
| `src/Dataloaders/__init__.py` | registrace loaderů `FeedsModel`, `FeedSourceModel`, `FeedsTypeModel` v `LoaderMap` |
| `src/ServiceDefinitions/ServiceContext.py` | registrace služeb v `ServiceRegistry` (`FeedsService`, `FeedSourceService`, `FeedsTypeService`) |
| `src/ServiceDefinitions/Domain_Social/` | samotné služby + `errors.py` |

**Vysvětlit:** DataLoader řeší problém N+1. Když se v jednom požadavku načítá 100 feedů podle ID, loader je sloučí do jednoho SQL dotazu a výsledky si pamatuje (cache v rámci požadavku).

---

## 2. Služby a autorizační pravidla (cca 2 min)

Všechny služby dědí z `BaseService`, který už má CRUD (`Create`, `ReadById`, `ReadPage`, `Update`, `Delete`). Já jsem tyto metody **přepsala tam, kde je potřeba kontrola vlastníka**.

### FeedsService (`FeedsService.py`)
- `Create` – `owner_id` se **vždy nastaví podle přihlášeného uživatele**. Klient si nemůže podvrhnout cizího vlastníka.
- `ReadById` – cizí feed vrátí chybu `FEED_NOT_OWNER`.
- `ReadPage` – vrací jen feedy přihlášeného uživatele (filtr `owner_id`).
- `Update` / `Delete` – nejdřív `EnsureUserIsOwnerForFeed`, při update nelze změnit `owner_id`.
- Bez přihlášeného uživatele → `FEED_USER_REQUIRED`.

### FeedSourceService (`FeedSourceService.py`)
Zdroj = „tento feed sleduje entitu X“.
- Zdroj smí spravovat jen uživatel, který vlastní **zdroj i nadřazený feed** (`EnsureUserIsOwnerForSource`).
- `Create` – zdroj lze přidat jen do vlastního feedu, `owner_id` se převezme z feedu.
- `Update` – `owner_id` a `feed_id` **nelze změnit** → `FEED_SOURCE_IMMUTABLE`.
- `GetSourcesForFeed` – všechny zdroje daného feedu (po kontrole vlastníka).
- `ReadPage` – jen zdroje, které patří uživateli a jsou ve feedu, který mu patří.

### FeedsTypeService (`FeedsTypeService.py`)
Stromový číselník typů feedů. Navíc `GetChildrenForType` – vrátí podřízené typy.
Číselník je společný pro všechny; kdo ho smí měnit, se bude řešit rolí v GQL vrstvě (3. PD).

### Chybové kódy (`errors.py`)
Každá chyba má **UUID kód** a popis ve slovníku `ERROR_MESSAGES`, jak požaduje zadání:

```python
FEED_NOT_OWNER = "d7b31e64-2c95-4a80-9f16-83e5b2c74019"
ERROR_MESSAGES = { FEED_NOT_OWNER: "You are not the owner of this feed", ... }
```

Služba vyhodí `ServiceExceptionWithCode`, `BaseService.ExecuteServiceMethod` ji v resolveru převede na typovanou GraphQL chybu (InsertError/UpdateError/DeleteError).

### Transakce
Loader při insert/update/delete **nevolá commit**. Commit/rollback dělá až `SessionCommitExtension` na konci celé GraphQL operace → mutace bude atomická.

---

## 3. Živá ukázka – testy (cca 2 min)

### a) Unit testy (bez databáze, s falešným loaderem)

```powershell
pytest tests/services -k "feed and not explicit" -o addopts="" -v
```

**Říct:** Unit testy používají falešný loader v paměti, takže testují čistě logiku služby – hlavně autorizaci. Ukázat názvy testů, např.:
- `test_other_user_cannot_modify_feed` – cizí uživatel nesmí upravit/smazat feed,
- `test_update_cannot_change_owner_or_feed` – nejde přepsat vlastníka ani feed,
- `test_cannot_read_foreign_source_by_id` – cizí zdroj nelze přečíst,
- `test_create_requires_user` – bez přihlášení nic nevznikne.

### b) Explicitní (integrační) testy proti PostgreSQL v Dockeru

```powershell
pytest tests/services -k feed -m explicit -o addopts="" -v
```

**Říct:** Tyto testy jdou přes skutečný `LoaderMap` a skutečnou databázi: vytvoří feed, načtou ho, upraví, přímo SQL dotazem ověří hodnotu v DB a smažou ho. Na konci je `rollback`, takže v databázi po testu nic nezůstane.

### c) Pokrytí kódu

```powershell
pytest tests/services -k feed -o addopts="" --cov=src/ServiceDefinitions/Domain_Social --cov-report=term-missing
```

Výsledek (unit + explicitní testy dohromady): `FeedsService` 100 %, `FeedsTypeService` 100 %, `FeedSourceService` 96 %, **celkem 98 %**.

**Říct na rovinu:** Samotné unit testy dávají 94 % – `FeedSourceService.ReadPage` pokrývá jen explicitní test proti databázi. Unit test pro `ReadPage` doplním.

---

## 4. Volitelně: data v databázi (pokud zbude čas / komise se zeptá)

Databáze v Dockeru je teď prázdná. Demo data ze `systemdata.json` nahraješ (jednou, předem):

```powershell
$env:DEMODATA="True"; python -m src.DBDefinitions.seed; Remove-Item Env:DEMODATA
```

Výpis:

```powershell
python -m src.DBDefinitions.main Feeds list "{}"
python -m src.DBDefinitions.main FeedsType list "{\"include\":[\"parent\"]}"
python -m src.DBDefinitions.main FeedSource list "{\"include\":[\"feed\"]}"
```

Případně tabulky `feeds`, `feed_sources`, `feedtypes` v pgAdminu (http://localhost:31122).

---

## 5. Problémy, které jsem řešila (do deníčku i na otázky)

1. **Přejmenování složky `Domain_social` → `Domain_Social`.** Import v `src/DBDefinitions/__init__.py` zůstal s malým `s` a celý projekt přestal jít importovat (Python rozlišuje velikost písmen i na Windows). Opraveno.
2. **Kontrola vlastníka na dvou úrovních.** U zdroje nestačí kontrolovat `owner_id` zdroje, musí se kontrolovat i vlastník feedu, jinak by šlo „podstrčit“ zdroj do cizího feedu.
3. **Neměnné atributy.** Update zdroje nesmí změnit `owner_id` ani `feed_id` – kontroluje se jak entita, tak `extraValues`.
4. **ID jako text vs. UUID.** Uživatel z kontextu má `id` často jako řetězec – služby ho převádějí na `uuid.UUID`, jinak by porovnání vlastníka vždy selhalo.

## 6. Co bude dál (3. PD – GQL vrstva)

- GQL typy, filtry, query a mutace pro Feed, FeedSource, FeedsType.
- Napojení na aktivity (`gql_social/Activities`) a zobrazení aktivit feedu **seřazených podle času**.
- Role pro úpravu číselníku typů, WhoAmIExtension, propojení do kontejneru `gql_social`.
- Demo data: feedy v `systemdata.json` mají `owner_id: null` – je potřeba doplnit UUID demo uživatele, jinak je přes služby nikdo neuvidí (služby vracejí jen vlastní feedy).
- Pozor do GQL vrstvy: do update inputu zdroje **nedávat** `feed_id` ani `owner_id` – výchozí hodnota `strawberry.UNSET` by se vyhodnotila jako pokus o změnu.

---

## Možné otázky komise – krátké odpovědi

- **Proč je autorizace ve službě a ne v resolveru?** Aby platila vždy, ať službu volá kdokoli (resolver, jiná služba, test). Resolver jen orchestruje.
- **Proč DataLoader?** Řeší N+1 dotazy a cachuje entity v rámci jednoho požadavku.
- **Jak zajistíte atomičnost?** Loader necommituje; commit/rollback dělá extension na konci operace.
- **Proč UUID chybové kódy?** Jsou jednoznačné napříč všemi subgrafy federace a klient (i AI) podle nich pozná, o jakou chybu jde.
