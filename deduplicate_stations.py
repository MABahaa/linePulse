import logging
from collections import defaultdict
from typing import Iterable, Optional

from sqlalchemy import Index
from sqlalchemy.exc import IntegrityError

from database import SessionLocal, engine, Station, ModelStation, TimeStudyRecord


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger("deduplicate_stations")


def choose_sequence(current: Optional[int], incoming: Optional[int]) -> Optional[int]:
    if current is None:
        return incoming
    if incoming is None:
        return current
    return min(current, incoming)


def iter_duplicate_groups(stations: Iterable[Station]):
    grouped: dict[tuple[str, str], list[Station]] = defaultdict(list)
    for station in stations:
        grouped[(station.name, station.stage)].append(station)

    for key, group in grouped.items():
        if len(group) > 1:
            yield key, sorted(group, key=lambda item: item.id)


def deduplicate_model_stations_for_primary(session, primary_station_id: int) -> None:
    assignments = (
        session.query(ModelStation)
        .filter(ModelStation.station_id == primary_station_id)
        .order_by(ModelStation.model_id.asc(), ModelStation.id.asc())
        .all()
    )

    seen_by_model: dict[int, ModelStation] = {}
    for assignment in assignments:
        existing = seen_by_model.get(assignment.model_id)
        if existing is None:
            seen_by_model[assignment.model_id] = assignment
            continue

        merged_sequence = choose_sequence(existing.sequence, assignment.sequence)
        if existing.sequence != merged_sequence:
            logger.info(
                "Updating sequence for model_id=%s station_id=%s from %s to %s",
                existing.model_id,
                existing.station_id,
                existing.sequence,
                merged_sequence,
            )
            existing.sequence = merged_sequence

        logger.info(
            "Removing duplicate ModelStation id=%s for model_id=%s station_id=%s",
            assignment.id,
            assignment.model_id,
            assignment.station_id,
        )
        session.delete(assignment)


def merge_station_group(session, stations: list[Station]) -> None:
    primary = stations[0]
    duplicates = stations[1:]

    logger.info(
        "Merging duplicate stations for (%s, %s). Primary station id=%s, duplicates=%s",
        primary.name,
        primary.stage,
        primary.id,
        [station.id for station in duplicates],
    )

    for duplicate in duplicates:
        assignments = (
            session.query(ModelStation)
            .filter(ModelStation.station_id == duplicate.id)
            .order_by(ModelStation.model_id.asc(), ModelStation.id.asc())
            .all()
        )

        for assignment in assignments:
            target = (
                session.query(ModelStation)
                .filter(
                    ModelStation.model_id == assignment.model_id,
                    ModelStation.station_id == primary.id,
                )
                .first()
            )

            if target:
                merged_sequence = choose_sequence(target.sequence, assignment.sequence)
                if target.sequence != merged_sequence:
                    logger.info(
                        "Merging sequence for model_id=%s primary_station_id=%s from %s to %s",
                        target.model_id,
                        target.station_id,
                        target.sequence,
                        merged_sequence,
                    )
                    target.sequence = merged_sequence

                logger.info(
                    "Dropping conflicting ModelStation id=%s during merge into station_id=%s",
                    assignment.id,
                    primary.id,
                )
                session.delete(assignment)
            else:
                logger.info(
                    "Reassigning ModelStation id=%s from station_id=%s to station_id=%s",
                    assignment.id,
                    duplicate.id,
                    primary.id,
                )
                assignment.station_id = primary.id

        time_studies = (
            session.query(TimeStudyRecord)
            .filter(TimeStudyRecord.station_id == duplicate.id)
            .all()
        )
        for record in time_studies:
            logger.info(
                "Reassigning TimeStudyRecord id=%s from station_id=%s to station_id=%s",
                record.id,
                duplicate.id,
                primary.id,
            )
            record.station_id = primary.id

        logger.info("Deleting duplicate Station id=%s", duplicate.id)
        session.delete(duplicate)

    deduplicate_model_stations_for_primary(session, primary.id)


def add_unique_indexes() -> None:
    station_index = Index(
        "uq_stations_name_stage",
        Station.__table__.c.name,
        Station.__table__.c.stage,
        unique=True,
    )
    model_station_index = Index(
        "uq_model_stations_model_id_station_id",
        ModelStation.__table__.c.model_id,
        ModelStation.__table__.c.station_id,
        unique=True,
    )

    for index in (station_index, model_station_index):
        try:
            index.create(bind=engine, checkfirst=True)
            logger.info("Ensured unique index exists: %s", index.name)
        except IntegrityError as exc:
            logger.error("Failed to create unique index %s: %s", index.name, exc)
            raise


def run() -> None:
    try:
        with SessionLocal() as session:
            with session.begin():
                stations = session.query(Station).order_by(Station.name.asc(), Station.stage.asc(), Station.id.asc()).all()
                duplicate_groups = list(iter_duplicate_groups(stations))

                if not duplicate_groups:
                    logger.info("No duplicate stations found.")
                else:
                    for _, group in duplicate_groups:
                        merge_station_group(session, group)

            add_unique_indexes()
            logger.info("Station deduplication completed successfully.")
    except IntegrityError as exc:
        logger.exception("Migration failed due to an integrity error: %s", exc)
        raise SystemExit(1) from exc
    except Exception as exc:
        logger.exception("Migration failed: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    run()
