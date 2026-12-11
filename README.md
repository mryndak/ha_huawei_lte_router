# Huawei LTE Router dla Home Assistanta

Integracja Home Assistanta (HACS) dla routerów LTE Huawei z interfejsem HiLink.
Udostępnia parametry radiowe i dane sieci operatora oraz pozwala sterować blokadą pasm
LTE, trybem sieci i wyborem sieci (PLMN).

Model docelowy: **B628-265 (4G CPE Pro 2)**. Inne routery z API HiLink korzystają
z tych samych punktów końcowych, ale nie były testowane; zakres dostępnych odczytów
i ustawień zależy od modelu i oprogramowania.

## Wymagania

* Home Assistant 2025.1 lub nowszy
* Router Huawei z API HiLink (`/api/...`) dostępny w sieci lokalnej
* Konto administratora routera
* Biblioteka `huawei-lte-api` ≥ 1.11.0 (instalowana automatycznie; ta sama, której
  używa wbudowana integracja `huawei_lte`)

## Instalacja

1. HACS → ⋮ → **Niestandardowe repozytoria** → `https://github.com/mryndak/ha_huawei_lte_router`,
   kategoria **Integracja**.
2. Zainstaluj **Huawei LTE Router** i zrestartuj Home Assistanta.
3. **Ustawienia → Urządzenia i usługi → Dodaj integrację → Huawei LTE Router**.

| Pole | Domyślnie | Opis |
|---|---|---|
| Adres routera | `http://192.168.8.1/` | Adres panelu WWW |
| Użytkownik | `admin` | |
| Hasło | | Hasło administratora |

### Opcje

| Opcja | Domyślnie | Opis |
|---|---|---|
| Odświeżanie | 30 s | Okres odpytywania routera (10–3600 s) |
| Zestawy pasm LTE | `1+3+7+20, 1+3+7, 3+7, 1+3, 3, 7, 20` | Pozycje listy **Pasma LTE**; zestawy oddzielone przecinkiem, pasma znakiem `+`. Zestawy z pasmami nieobsługiwanymi przez router są pomijane. |

## Encje

### Czujniki

| Encja | Jednostka | Źródło (`/api/...`) |
|---|---|---|
| RSRP, RSSI | dBm | `device/signal` |
| RSRQ, SINR | dB | `device/signal` |
| Siła sygnału (kreski) | 0–5 | `monitoring/status` |
| Pasmo główne | np. `B3 (1800 MHz)` | `device/signal` |
| Szerokość kanału pobierania / wysyłania | MHz | `device/signal` |
| Moc nadawania¹ | dBm (PUSCH; pozostałe w atrybutach) | `device/signal` |
| CQI¹, MCS pobierania / wysyłania¹ | | `device/signal` |
| ID komórki¹, PCI¹, eNodeB ID¹, TAC¹, EARFCN¹ | | `device/signal` |
| Częstotliwość pobierania / wysyłania¹ | MHz | `device/signal` |
| Tryb transmisji¹ | | `device/signal` |
| Typ sieci | `LTE`, `LTE+`, `HSPA+`… | `monitoring/status` |
| Stan połączenia | enum | `monitoring/status` |
| Operator | nazwa; atrybuty: kod PLMN, technologia, tryb wyboru sieci | `net/current-plmn`, `net/register` |
| Włączone pasma LTE | np. `B1+B3+B7 (2100/1800/2600 MHz)`; atrybuty: maska, częstotliwości, pasma obsługiwane | `net/net-mode` |
| Dostępne sieci | liczba; atrybut: lista sieci z ostatniego wyszukiwania | `net/plmn-list` |
| Adres IP WAN¹ | | `device/information` |
| Prędkość pobierania / wysyłania | Mbit/s | `monitoring/traffic-statistics` |
| Pobrane / wysłane dane | GB | `monitoring/traffic-statistics` |

¹ encja diagnostyczna

### Czujniki binarne

| Encja | Stan „włączony” |
|---|---|
| Agregacja pasm (LTE+) | `CurrentNetworkTypeEx` = LTE+ (agregacja nośnych aktywna) |
| Połączenie z internetem | `ConnectionStatus` = 901 |
| Roaming | `RoamingStatus` = 1 |

### Sterowanie

| Encja | Typ | Działanie |
|---|---|---|
| Pasma LTE | select | Ustawia maskę pasm LTE z listy zestawów lub `Wszystkie (auto)`. Maska spoza zestawów jest pokazywana jako dodatkowa pozycja. |
| Pasmo `Bn` | switch | Jeden przełącznik na każde pasmo obsługiwane przez router (`net/net-mode-list`). Wyłączenie ostatniego włączonego pasma jest odrzucane. |
| Tryb sieci | select | `NetworkMode`: automatyczny, tylko 4G, tylko 3G… (lista zależna od routera) |
| Wyszukiwanie sieci | select | Automatyczne / ręczne (`net/register`). Ręczne bez wskazanej sieci rejestruje router w bieżącej sieci. |
| Sieć operatora | select | Ręczny wybór sieci (PLMN + RAT) spośród wyników wyszukiwania; sieci zabronione są pomijane |
| Wyszukaj sieci | button | Uruchamia wyszukiwanie sieci w tle |
| Wi-Fi | switch | Włącza / wyłącza wszystkie nadajniki Wi-Fi (`wlan/status-switch-settings`). Tworzony, gdy router udostępnia ten punkt końcowy. |
| Wi-Fi 2,4 GHz, Wi-Fi 5 GHz | switch | Osobne nadajniki; tworzone przy routerach dwuzakresowych |
| Uruchom ponownie | button | Restart routera (`device/control`, `Control=1`) |
| Preferowane pasmo główne | select | Pasmo, które ustawia przycisk **Wymuś pasmo główne**. Sam wybór nie zmienia routera; wartość jest przywracana po restarcie Home Assistanta. |
| Wymuś pasmo główne | button | Wymusza pasmo z listy **Preferowane pasmo główne** jako główne (patrz [Pasmo główne](#pasmo-główne)). Działa w tle; niedostępny, dopóki pasmo nie jest wybrane lub wymuszanie trwa. |

Zmiana pasm zachowuje tryb sieci, a zmiana trybu sieci zachowuje maskę pasm.
Przełączanie Wi-Fi zmienia wyłącznie pole `wifienable` nadajników; nazwy sieci i hasła
nie są przesyłane.

Pasma są opisane częstotliwością, np. `B1 (2100 MHz)`, `B38 (2600 MHz TDD)`, a zestawy
`B1+B3+B7 (2100/1800/2600 MHz)`.

## Akcje

### `huawei_lte_router.set_lte_bands`

| Pole | Wymagane | Opis |
|---|---|---|
| `bands` | tak | Pasma: `"B1+B3+B7"`, `"1,3,7"` albo lista `[1, 3, 7]` |
| `config_entry_id` | przy kilku routerach | Router docelowy |

```yaml
action: huawei_lte_router.set_lte_bands
data:
  bands: "B1+B3+B7+B20"
```

### `huawei_lte_router.scan_networks`

Wyszukuje sieci operatorów i zwraca ich listę (`numeric`, `rat`, `name`, `state`, `label`).

```yaml
action: huawei_lte_router.scan_networks
response_variable: wynik
```

### `huawei_lte_router.force_primary_band`

Ustawia wskazane pasmo jako główne (PCC), a pozostałe pasma zestawu jako dodatkowe.
Szczegóły w [Pasmo główne](#pasmo-główne).

| Pole | Wymagane | Opis |
|---|---|---|
| `band` | tak | Pasmo główne: `"B7"` albo `7` |
| `bands` | nie | Zestaw pasm na koniec, np. `"B1+B7"`; domyślnie obecnie włączone pasma. Musi zawierać `band`. |
| `timeout` | nie | Czas oczekiwania na połączenie na paśmie `band` (10–600 s, domyślnie 120) |
| `config_entry_id` | przy kilku routerach | Router docelowy |

Odpowiedź: `success` (pasmo główne to `band` po zakończeniu), `changed` (czy zmieniano
pasma), `primary_band`, `bands`, `elapsed` (s), `message`.

```yaml
action: huawei_lte_router.force_primary_band
data:
  band: B7
  bands: B1+B7
response_variable: wynik
```

## Pasmo główne

Router nie udostępnia wyboru pasma głównego; wybiera je sieć operatora (priorytety
komórek, progi sygnału). Maska pasm decyduje tylko, z których pasm router może
korzystać. Wymuszanie wykorzystuje to, że przy działającym połączeniu sieć zwykle
zostawia pasmo główne i dokłada nośne dodatkowe:

1. maska pasm zostaje ograniczona do pasma `band`, router łączy się na nim ponownie,
2. integracja czeka (co 5 s), aż czujnik pasma głównego pokaże `band`, najdłużej `timeout`,
3. po 10 s wraca docelowy zestaw pasm; pozostałe pasma dołączają jako dodatkowe (CA),
4. przez 30 s integracja obserwuje pasmo główne i zwraca wynik.

Jeśli router nie połączy się na paśmie `band` w czasie `timeout`, zestaw pasm zostaje
przywrócony, a akcja kończy się błędem. Zestaw pasm jest przywracany także przy
przerwaniu (np. zatrzymaniu Home Assistanta). Gdy `band` już jest pasmem głównym,
a zestaw pasm się zgadza, nic nie jest zmieniane.

Efekt trwa do ponownego połączenia z siecią (zerwanie połączenia, restart routera,
przełączenie komórki), po którym sieć znów wybiera pasmo główne sama. Wymuszanie
przerywa transmisję danych dwukrotnie, zwykle na 10–30 s.

Przykład automatyzacji przywracającej B7 jako pasmo główne:

```yaml
triggers:
  - trigger: state
    entity_id: sensor.huawei_b628_265_pasmo_glowne
    to: "B1 (2100 MHz)"
    for: "00:05:00"
actions:
  - action: huawei_lte_router.force_primary_band
    data:
      band: B7
mode: single
max_exceeded: silent
```

## Uwagi techniczne

* **Agregacja pasm.** Router zestawia agregację nośnych (CA) sam, a kombinacje pasm
  wyznacza sieć operatora. Integracja ogranicza tylko zbiór pasm, z których router może
  korzystać. Zestaw, który nie zawiera kombinacji obsługiwanej przez stację bazową,
  wyłącza agregację, co widać na czujniku **Agregacja pasm (LTE+)**. Uplink zwykle
  korzysta tylko z nośnej głównej.
* **Przerwy w połączeniu.** Zmiana pasm lub trybu sieci powoduje ponowne połączenie
  z siecią (zwykle 10–30 s). Wyszukiwanie sieci trwa do kilku minut i przez ten czas
  transmisja danych jest przerwana.
* **Ręczny wybór sieci.** Rejestracja w sieci bez umowy roamingowej pozostawia router
  bez transmisji danych. Powrót do wyszukiwania automatycznego jest możliwy z sieci
  lokalnej.
* **Restart i Wi-Fi.** Restart przerywa połączenie z internetem na czas uruchamiania
  routera (zwykle 1–2 min); encje są w tym czasie niedostępne, a po powrocie routera
  integracja loguje się ponownie. Wyłączenie Wi-Fi rozłącza urządzenia połączone
  bezprzewodowo z routerem; jeśli Home Assistant łączy się z routerem przez jego Wi-Fi,
  ponowne włączenie z poziomu Home Assistanta nie będzie możliwe.
* **Wyniki wyszukiwania** są przechowywane w pamięci do restartu Home Assistanta.
* **Sesje.** Router ogranicza liczbę sesji administratora. Równoległe logowanie
  (panel WWW, integracja `huawei_lte`) może unieważnić sesję; integracja loguje się
  wtedy ponownie automatycznie. Nieprawidłowe dane logowania uruchamiają ponowne
  uwierzytelnienie w Home Assistancie.
* **Logowanie SCRAM.** Routery z interfejsem „emui webui 6.0” (np. B628-265) wymagają
  logowania SCRAM (`user/challenge_login`, `user/authentication_login`). Biblioteka
  `huawei-lte-api` obsługuje je od wersji 3.0; dla wersji 1.11 (stabilny Home
  Assistant) integracja zawiera implementację przeniesioną z `huawei-lte-api` 3.0.

## Testy

Testy uruchamiają Home Assistanta (`pytest-homeassistant-custom-component`).
Integracja łączy się przez `huawei-lte-api` z atrapą routera działającą jako serwer
HTTP (logowanie SCRAM i SHA256, tokeny CSRF, sesja, odczyty i zapisy ustawień).
CI uruchamia testy dla `huawei-lte-api` 1.11.0 i 3.0.0 oraz walidację HACS i hassfest.

```bash
pip install -r requirements_test.txt
python -m pytest -q
```

W Dockerze (np. na Windows):

```bash
docker build -t ha-huawei-lte-router-tests -f tests/Dockerfile .
docker run --rm -v "$PWD:/src" ha-huawei-lte-router-tests
```

## Licencja

GPL-3.0
