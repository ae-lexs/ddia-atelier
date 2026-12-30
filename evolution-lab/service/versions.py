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


VERSIONS = {"v1": V1}


def current():
    name = os.environ.get("SCHEMA", "")
    if name not in VERSIONS:
        raise SystemExit(f"SCHEMA must be one of {', '.join(VERSIONS)}, not '{name}'")
    return VERSIONS[name]()
