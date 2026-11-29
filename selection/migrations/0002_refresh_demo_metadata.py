from django.db import migrations

ADDRESSES = (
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
OLD_SOURCE = "Учебный набор: все адреса и значения шести критериев условные; не являются данными объявлений или исследованием рынка."
OLD_DESCRIPTION = "Демонстрационное помещение. Пешеходный поток — среднее за семь одинаковых дней; население и конкуренты измерены в указанных радиусах."


def update_demo_metadata(apps, schema_editor):
    premises = apps.get_model("selection", "Premise").objects.using(schema_editor.connection.alias).filter(is_demo=True)
    for demo_key, old_address, new_address in ADDRESSES:
        premises.filter(demo_key=demo_key, address=old_address).update(address=new_address)
    premises.filter(data_source=OLD_SOURCE).update(data_source="Учебный набор")
    premises.filter(description=OLD_DESCRIPTION).update(description="")


class Migration(migrations.Migration):
    dependencies = [("selection", "0001_initial")]

    operations = [
        migrations.RunPython(update_demo_metadata, migrations.RunPython.noop),
    ]
