# Huawei LTE Router (pasma, sygnał, sieć) dla Home Assistanta

Integracja dla routerów LTE Huawei z interfejsem HiLink (np. **B628-265 4G CPE Pro 2**,
B535, B818, B525, B612): odczyt sygnału jak w oficjalnej integracji `huawei_lte`, a do
tego **zmiana pasm LTE (blokada pasm / agregacja)**, **tryb sieci** i **ręczny wybór
sieci operatora**.

## Instalacja (HACS)

1. HACS → menu ⋮ → **Niestandardowe repozytoria** → adres
   `https://github.com/mryndak/ha_huawei_lte_router`, kategoria **Integracja**.
2. Wyszukaj **Huawei LTE Router (pasma, sygnał, sieć)** i zainstaluj, potem zrestartuj HA.
3. **Ustawienia → Urządzenia i usługi → Dodaj integrację → Huawei LTE Router**.
   Podaj adres panelu (domyślnie `http://192.168.8.1/`), użytkownika (`admin`) i hasło.

Hasło jest przechowywane tylko w konfiguracji Home Assistanta.

## Co dostajesz

**Sygnał:** RSRP, RSRQ, RSSI, SINR, liczba kresek, pasmo główne (np. `B3`), szerokość
kanału pobierania i wysyłania, moc nadawania, CQI, MCS, ID komórki, PCI, eNodeB ID, TAC,
EARFCN, częstotliwości (część jako encje diagnostyczne).

**Sieć:** operator (z kodem sieci i technologią), typ sieci (`LTE` / `LTE+`), stan
połączenia, adres IP WAN, prędkość i ilość pobranych/wysłanych danych.
Czujniki binarne: **Agregacja pasm (LTE+)**, połączenie z internetem, roaming.

**Sterowanie:**

| Encja | Co robi |
|---|---|
| Lista **Pasma LTE** | Zestaw włączonych pasm, np. `B1+B3+B7+B20`, `B3+B7`, `Wszystkie (auto)`. Zestawy ustawisz w opcjach. |
| Przełączniki **Pasmo Bn** | Włączanie i wyłączanie pojedynczych pasm obsługiwanych przez router. Ostatniego pasma nie da się wyłączyć. |
| Lista **Tryb sieci** | Automatyczny / tylko 4G / tylko 3G … (zależnie od routera). |
| Lista **Wyszukiwanie sieci** | Automatyczne albo ręczne. Ręczne bez wskazania sieci zostawia router w obecnej sieci. |
| Przycisk **Wyszukaj sieci** | Skanuje dostępne sieci operatorów. Wynik trafia do czujnika **Dostępne sieci** i listy **Sieć operatora**. |
| Lista **Sieć operatora** | Ręczny wybór sieci (np. `Orange (26003) 4G`). Sieci zabronione nie są proponowane. |

Usługi do automatyzacji:

```yaml
action: huawei_lte_router.set_lte_bands
data:
  bands: "B1+B3+B7"        # albo "1,3,7" lub lista [1, 3, 7]
```

```yaml
action: huawei_lte_router.scan_networks   # zwraca listę sieci (response_variable)
```

## O agregacji pasm (ważne)

Router sam łączy pasma (Carrier Aggregation), ale o tym, które pasma połączy, decyduje
stacja bazowa operatora. Integracja może tylko **ograniczyć** listę pasm, z których router
korzysta. Zbyt wąski zestaw może **wyłączyć agregację i obniżyć prędkość**: w testach na
B628 w sieci Play zestaw `B3+B7` dał ok. 85 Mbit/s zamiast ok. 130 Mbit/s przy
`B1+B3+B7+B20`, bo nadajnik nie łączył B3 z B7. Po każdej zmianie zrób test prędkości
i obserwuj czujnik **Agregacja pasm (LTE+)**.

Wysyłanie zwykle idzie tylko pasmem głównym, więc zestaw pasm wpływa na nie głównie przez
to, które pasmo zostanie głównym.

## Uwagi

* Zmiana pasm lub trybu sieci powoduje krótkie (10–30 s) zerwanie internetu.
* **Wyszukiwanie sieci trwa do kilku minut i przerywa połączenie z internetem.**
* Ręczny wybór obcej sieci bez roamingu krajowego zostawi router bez internetu; wróć
  wtedy do wyszukiwania automatycznego (z HA w sieci lokalnej działa to nadal).
* Lista sieci z wyszukiwania jest pamiętana do restartu Home Assistanta.
* Router Huawei ma ograniczoną liczbę sesji administratora. Jeśli równolegle używasz
  oficjalnej integracji `huawei_lte` lub panelu w przeglądarce, mogą się nawzajem
  wylogowywać (integracja loguje się wtedy ponownie sama).

## Zgodność

Integracja korzysta z biblioteki `huawei-lte-api` w wersji dostarczanej z Home
Assistantem (1.11 w wersji stabilnej, 3.x w dev), więc nie koliduje z oficjalną
integracją `huawei_lte`. Nowsze routery (interfejs „emui webui 6.0”, np. B628-265)
logują się przez SCRAM. Biblioteka 1.11 go nie zna, dlatego integracja ma własną
implementację, przeniesioną z `huawei-lte-api` 3.0.

## Testy

Testy uruchamiają prawdziwego Home Assistanta, a integracja łączy się przez bibliotekę
`huawei-lte-api` z atrapą routera po HTTP (logowanie, tokeny CSRF, sesja, zapisy).

```bash
pip install -r requirements_test.txt
python -m pytest -q
```

Na Windows (Home Assistant nie działa natywnie):

```bash
docker build -t ha-huawei-lte-router-tests -f tests/Dockerfile .
docker run --rm -v "$PWD:/src" ha-huawei-lte-router-tests
```

## Licencja

GPL-3.0
