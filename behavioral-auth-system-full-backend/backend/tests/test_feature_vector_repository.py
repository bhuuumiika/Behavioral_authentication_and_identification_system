from __future__ import annotations

import datetime as dt

from app.db.models.enums import FeatureVectorSource, Modality
from app.repositories.feature_vector_repository import FeatureVectorRepository
from app.repositories.user_repository import UserRepository


def _make_user(db_session):
    return UserRepository(db_session).create(username="heidi")


def test_create_feature_vector_round_trips_features_dict(db_session, now):
    user = _make_user(db_session)
    repo = FeatureVectorRepository(db_session)

    features = {"mean_hold_time": 0.083, "flight_time_std": 0.021, "typing_speed_wpm": 62.4}
    vector = repo.create(
        user_id=user.id,
        modality=Modality.KEYSTROKE,
        window_start=now,
        window_end=now + dt.timedelta(seconds=30),
        window_size_seconds=30,
        features=features,
        source=FeatureVectorSource.LIVE,
    )
    db_session.commit()

    reloaded = repo.get(vector.id)
    assert reloaded.features == features


def test_encrypted_column_is_not_plaintext_on_disk(db_session, now):
    """
    Verify the raw bytes SQLAlchemy would write for `features` are not a
    readable JSON string — i.e. encryption is actually happening, not a
    no-op passthrough.
    """
    user = _make_user(db_session)
    repo = FeatureVectorRepository(db_session)
    features = {"velocity_mean": 145.2}

    vector = repo.create(
        user_id=user.id,
        modality=Modality.MOUSE,
        window_start=now,
        window_end=now,
        window_size_seconds=15,
        features=features,
    )
    db_session.commit()

    from app.db.types import EncryptedJSON

    raw_bytes = EncryptedJSON().process_bind_param(features, None)
    assert b"velocity_mean" not in raw_bytes
    assert vector.features == features  # ORM layer transparently decrypts


def test_list_for_user_filters_by_modality_and_source(db_session, now):
    user = _make_user(db_session)
    repo = FeatureVectorRepository(db_session)

    repo.create(
        user_id=user.id,
        modality=Modality.KEYSTROKE,
        window_start=now,
        window_end=now,
        window_size_seconds=30,
        features={"a": 1},
        source=FeatureVectorSource.ENROLLMENT,
    )
    repo.create(
        user_id=user.id,
        modality=Modality.MOUSE,
        window_start=now,
        window_end=now,
        window_size_seconds=30,
        features={"b": 2},
        source=FeatureVectorSource.LIVE,
    )
    db_session.commit()

    keystroke_only = repo.list_for_user(user.id, modality=Modality.KEYSTROKE)
    assert len(keystroke_only) == 1
    assert keystroke_only[0].features == {"a": 1}

    enrollment_only = repo.enrollment_vectors(user.id, Modality.KEYSTROKE)
    assert len(enrollment_only) == 1


def test_latest_for_user_returns_most_recent_window(db_session, now):
    user = _make_user(db_session)
    repo = FeatureVectorRepository(db_session)

    repo.create(
        user_id=user.id,
        modality=Modality.KEYSTROKE,
        window_start=now - dt.timedelta(minutes=5),
        window_end=now - dt.timedelta(minutes=4, seconds=30),
        window_size_seconds=30,
        features={"order": "old"},
    )
    repo.create(
        user_id=user.id,
        modality=Modality.KEYSTROKE,
        window_start=now,
        window_end=now + dt.timedelta(seconds=30),
        window_size_seconds=30,
        features={"order": "new"},
    )
    db_session.commit()

    latest = repo.latest_for_user(user.id, Modality.KEYSTROKE)
    assert latest.features == {"order": "new"}


def test_purge_older_than_removes_stale_vectors(db_session, now):
    user = _make_user(db_session)
    repo = FeatureVectorRepository(db_session)

    old = repo.create(
        user_id=user.id,
        modality=Modality.APPLICATION_USAGE,
        window_start=now - dt.timedelta(days=10),
        window_end=now - dt.timedelta(days=10),
        window_size_seconds=60,
        features={"stale": True},
    )
    recent = repo.create(
        user_id=user.id,
        modality=Modality.APPLICATION_USAGE,
        window_start=now,
        window_end=now,
        window_size_seconds=60,
        features={"stale": False},
    )
    db_session.commit()

    deleted_count = repo.purge_older_than(cutoff=now - dt.timedelta(days=1))
    db_session.commit()

    assert deleted_count == 1
    assert repo.get(old.id) is None
    assert repo.get(recent.id) is not None
