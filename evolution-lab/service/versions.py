"""What each version of the code knows. SCHEMA picks one when a writer or a reader starts.

A version is a schema plus two functions: `encode` turns a source row into
bytes, `decode` turns bytes into what the finance report needs. A reader knows
only its own schema, and doesn't look at the envelope's schema version.
Decoded money is in cents, or None when the reader finds it isn't recorded.
"""

import os
import subprocess

from google.protobuf import descriptor_pb2, descriptor_pool, message_factory


def message(schema):
    """The Trip class, from the .proto file, compiled by buf when the process starts."""
    image = subprocess.run(["buf", "build", f"schema/{schema}", "-o", "-#format=binpb"], check=True, capture_output=True).stdout
    pool = descriptor_pool.DescriptorPool()
    for f in descriptor_pb2.FileDescriptorSet.FromString(image).file:
        pool.Add(f)
    return message_factory.GetMessageClass(pool.FindMessageTypeByName("taxi.Trip"))


class V1:
    number = 1
    reads = writes = "old"         # the money fields; services report them

    def __init__(self):
        self.Trip = message("v1")

    def encode(self, total, fare, surcharge, vendor, payment, pickup, dropoff):
        # None leaves an optional field absent; 0.0 writes it.
        return self.Trip(total_amount=total, fare_amount=fare, congestion_surcharge=surcharge, vendor_id=vendor,
                         payment_type=payment, pickup_ny_local=pickup, dropoff_ny_local=dropoff).SerializeToString()

    def decode(self, payload):
        """(total, fare, congestion surcharge) in cents."""
        t = self.Trip.FromString(payload)
        return (round(t.total_amount * 100) if t.HasField("total_amount") else None,
                round(t.fare_amount * 100) if t.HasField("fare_amount") else None,
                round(t.congestion_surcharge * 100) if t.HasField("congestion_surcharge") else None)


def cents(dollars):
    return None if dollars is None else round(dollars * 100)


class V2(V1):
    """What the three variants share: the source's dollars are written as whole cents, and read back as they are."""
    number = 2
    schema = None
    fields = ("total_amount", "fare_amount", "congestion_surcharge")
    unit = staticmethod(cents)
    extra = {}

    def __init__(self):
        self.Trip = message(self.schema)

    def encode(self, total, fare, surcharge, vendor, payment, pickup, dropoff):
        money = dict(zip(self.fields, map(self.unit, (total, fare, surcharge))))
        return self.Trip(**money, **self.extra, vendor_id=vendor, payment_type=payment,
                         pickup_ny_local=pickup, dropoff_ny_local=dropoff).SerializeToString()

    def decode(self, payload):
        t = self.Trip.FromString(payload)
        return tuple(round(getattr(t, f)) if t.HasField(f) else None for f in self.fields)


class A(V2):
    """New type, same field: int64 cents."""
    schema = "a"


class B(V2):
    """New unit, same type: a double that holds cents."""
    schema = "b"


class C(V2):
    """New fields and a currency. The reader doesn't check the currency."""
    schema = "c"
    reads = writes = "new"
    fields = ("total_minor", "fare_minor", "congestion_surcharge_minor")
    extra = {"currency": "usd"}


class Both(V1):
    """Change C in steps. This reader understands both forms, and this writer writes both."""
    number = 2
    reads = writes = "old and new"
    old = V2.fields
    new = C.fields

    def __init__(self):
        self.Trip = message("steps")

    def money(self, *dollars):
        return dict(zip(self.old, dollars)) | dict(zip(self.new, map(cents, dollars)))

    def encode(self, total, fare, surcharge, vendor, payment, pickup, dropoff):
        return self.Trip(**self.money(total, fare, surcharge), currency="usd", vendor_id=vendor, payment_type=payment,
                         pickup_ny_local=pickup, dropoff_ny_local=dropoff).SerializeToString()

    def decode(self, payload):
        t = self.Trip.FromString(payload)
        return tuple(getattr(t, new) if t.HasField(new) else from_old(t, old) for old, new in zip(self.old, self.new))

    def forms(self, payload):
        """The money as each form states it, in cents: (old, new). An absent field is None."""
        t = self.Trip.FromString(payload)
        return (tuple(from_old(t, f) for f in self.old),
                tuple(getattr(t, f) if t.HasField(f) else None for f in self.new))


def from_old(t, field):
    """The conversion: an old field's dollars as cents. It knows this one change and nothing else."""
    return cents(getattr(t, field)) if t.HasField(field) else None


class New(Both):
    """The last step's writer: only the new fields. The reader is the same one."""
    number = 3
    writes = "new"

    def money(self, *dollars):
        return dict(zip(self.new, map(cents, dollars)))


VERSIONS = {"v1": V1, "a": A, "b": B, "c": C, "both": Both, "new": New}


def current():
    name = os.environ.get("SCHEMA", "")
    if name not in VERSIONS:
        raise SystemExit(f"SCHEMA must be one of {', '.join(VERSIONS)}, not '{name}'")
    return VERSIONS[name]()
