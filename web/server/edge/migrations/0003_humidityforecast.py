import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('edge', '0002_measurement'),
        ('habitat', '0005_easyrep_brand'),
    ]

    operations = [
        migrations.CreateModel(
            name='HumidityForecast',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('origin_at', models.DateTimeField()),
                ('generated_at', models.DateTimeField()),
                ('model_sha256', models.CharField(max_length=64)),
                ('node_id', models.CharField(max_length=64)),
                ('result', models.JSONField()),
                ('enclosure', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='habitat.enclosure')),
                ('gateway', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='edge.gateway')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('enclosure', 'gateway', 'origin_at', 'model_sha256'), name='unique_humidity_forecast')],
            },
        ),
    ]
