from django.db import models


class FuelStation(models.Model):
    """A truck stop from the assessment's price list, placed at its city's centre."""

    opis_id = models.IntegerField(unique=True)
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=2)
    price = models.DecimalField(max_digits=6, decimal_places=4, help_text="USD per gallon")
    lat = models.FloatField()
    lon = models.FloatField()

    class Meta:
        indexes = [models.Index(fields=["lat", "lon"])]

    def __str__(self):
        return f"{self.name} ({self.city}, {self.state}) ${self.price}"


class Place(models.Model):
    """US Census place, used to geocode 'City, ST' inputs without an external call."""

    name = models.CharField(max_length=120)
    name_key = models.CharField(max_length=120)
    state = models.CharField(max_length=2)
    lat = models.FloatField()
    lon = models.FloatField()

    class Meta:
        indexes = [models.Index(fields=["state", "name_key"])]

    def __str__(self):
        return f"{self.name}, {self.state}"
