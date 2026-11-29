"""Presentation replacements for the original demonstration fixtures."""

LEGACY_SOURCE = "Учебный набор: все адреса и значения шести критериев условные; не являются данными объявлений или исследованием рынка."
LEGACY_DESCRIPTION = "Демонстрационное помещение. Пешеходный поток — среднее за семь одинаковых дней; население и конкуренты измерены в указанных радиусах."
DEMO_ADDRESSES = (
    ("north", "Учебный проспект, 12", "Комендантский проспект, 12"),
    ("park", "Учебная парковая улица, 8", "Долгоозёрная улица, 8"),
    ("crossroads", "Учебная торговая улица, 21", "проспект Испытателей, 21"),
    ("quiet", "Учебный тихий проспект, 4", "Богатырский проспект, 4"),
    ("new", "Учебная новая улица, 30", "Парашютная улица, 30"),
    ("transit", "Учебная станционная улица, 6", "Торфяная дорога, 6"),
    ("window", "Учебная широкая улица, 17", "улица Савушкина, 17"),
    ("yard", "Учебный дворовый переулок, 9", "Серебристый бульвар, 9"),
    ("upper", "Учебная высотная улица, 3", "проспект Королёва, 3"),
    ("renovation", "Учебная строительная улица, 11", "Планерная улица, 11"),
)


def display_demo_metadata(snapshot):
    """Return display metadata without modifying a saved calculation."""
    displayed = dict(snapshot)
    if displayed.get("is_demo"):
        for _, old_address, new_address in DEMO_ADDRESSES:
            if displayed.get("address") == old_address:
                displayed["address"] = new_address
                break
        if displayed.get("data_source") == LEGACY_SOURCE:
            displayed["data_source"] = "Учебный набор"
        if displayed.get("description") == LEGACY_DESCRIPTION:
            displayed["description"] = ""
    return displayed
