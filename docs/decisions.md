# Design decisions

A short record of the design decisions in Overcoach and the reasons behind them. Each entry lists the alternatives that were considered.

## 1. Custom user model from the start

**Date:** 2026-11-02

**Decision:** `accounts.User` extends `AbstractUser` and is set as `AUTH_USER_MODEL` before the first migration. Email is required and unique. Users still log in with their username.

**Why:** Swapping the user model after the first migration is a well-known pain point in Django. It usually means resetting the database. Setting it up on day one takes a few minutes and keeps the model open to future changes.

## 2. PostgreSQL in Docker Compose

**Date:** 2026-11-03

**Decision:** The database runs in a Docker Compose service with a named volume. For now, Django runs on the host and connects to the container.

**Why:** Development runs on the same database engine as production, which SQLite cannot offer. The named volume keeps data when the container is recreated.

## 3. Separate development dependencies

**Date:** 2026-11-04

**Decision:** `requirements.txt` holds runtime dependencies only. `requirements-dev.txt` includes it via `-r requirements.txt` and adds development tools such as pytest and pytest-django. Packages are added by hand rather than with `pip freeze`.

**Why:** The production image stays smaller and has a smaller attack surface, because every unused package is a potential vulnerability. The runtime file also shows exactly what the application depends on.

## 4. pytest with pytest-django

**Date:** 2026-11-04

**Decision:** Tests run with pytest and pytest-django. Configuration lives in `pytest.ini` at the repository root.

**Why:** Plain `assert` statements, fixtures, and `pytest.raises` keep tests short and readable. Database access is opt-in per test, so it is always clear which tests touch the database.

## 5. Email enforced by a custom user manager

**Date:** 2026-11-04

**Context:** `create_user` does not run model validation. A user without an email was saved successfully, and only a second user without an email failed, by accident, on the `UNIQUE` constraint, because both had an empty string as their email.

**Decision:** `EmailRequiredUserManager` extends Django's `UserManager` and overrides `create_user` and `create_superuser`, keeping their original signatures. Both reject a missing, empty, or whitespace-only email with a `ValueError` and pass the email on with surrounding whitespace stripped.

**Alternatives considered:**

- Extending `BaseUserManager`: would mean re-implementing behaviour that `UserManager` already provides.
- Overriding the private `_create_user`: relies on Django internals.

**Known limitation (resolved in 22):** The manager only guards the `create_user` / `create_superuser` path. `User.objects.create()`, `save()` after editing a user, and raw SQL bypass it. Database constraints now close that gap; the manager stays for its clear `ValueError` at creation time.

## 6. Excluded exercises as a many-to-many relation on Profile

**Date:** 2026-11-04

**Decision:** Excluded exercises are a many-to-many field on `Profile` pointing to `Exercise`, not a field on `Exercise`.

**Why:** `Exercise` is a shared dictionary. The same exercise can be excluded by some users and not by others, so exclusion belongs to the user, not to the exercise.

## 7. Profile lives in the training app

**Date:** 2026-11-04

**Decision:** `Profile` (one-to-one with `User`) is defined in `training`, not in `accounts`.

**Why:** The profile holds training data: goal, level, and excluded exercises. If it lived in `accounts`, its relation to `Exercise` would make `accounts` depend on `training`, while `training` already depends on the user. That is a circular dependency between apps. With `Profile` in `training`, dependencies point one way (`training` → `accounts`), and `accounts` stays responsible for authentication only.

## 8. Profile holds stable data only

**Date:** 2026-11-04

**Decision:** `Profile` contains `user`, `date_of_birth`, `goal`, `level`, and `excluded_exercises`. Body weight, body measurements, and progress photos will be separate models, each with a date and linked to the user.

**Why:** Weight, measurements, and photos change over time, and tracking progress is the core of the app. Storing them as single fields on the profile would overwrite history and keep only the latest value.

## 9. Profiles are created explicitly, not by a signal

**Date:** 2026-11-04

**Decision:** A profile is created explicitly by a service function in `training` that takes the user and the onboarding data. That is the only place in the code that creates profiles. `goal` and `level` are required fields with no defaults. Later, views that need a profile will redirect users without one to onboarding.

**Alternative considered:** A `post_save` signal on `User` (checking `created`) that creates a profile with default values (goal: muscle building, level: beginner).

**Why explicit creation wins:**

- Default values would be made-up data. If onboarding were skipped, the AI would generate a plan from values the user never gave. A missing profile is an honest, checkable state: onboarding is not finished.
- Without defaults, the database guarantees that every profile is complete.
- Profile creation is visible where it happens. A signal would silently create profiles from tests, the admin, and `createsuperuser`, and it does not fire on `bulk_create`.

**Trade-off:** Accessing `user.profile` for a user without a profile raises an exception, which has to be handled in one place: the redirect to onboarding.

## 10. Exercise names are unique; exercises come from a curated library

**Date:** 2026-11-04

**Decision:** `Exercise.name` is unique. The app ships with a curated library of exercises that users choose from, rather than users creating their own.

**Open question:** `unique=True` is case-sensitive in PostgreSQL, so "Squat" and "squat" can both be saved. Case-insensitive uniqueness still needs to be decided. If users are ever allowed to add their own exercises, uniqueness will need to be scoped per user instead of global.

## 11. Training plan relations are foreign keys

**Date:** 2026-11-05

**Decision:** Every relation in the training plan is a `ForeignKey` on the "many" side:

- `TrainingBlock` → user (`settings.AUTH_USER_MODEL`)
- `PlannedDay` → `TrainingBlock`
- `PlannedExercise` → `PlannedDay`
- `PlannedExercise` → `Exercise`

**Alternatives considered:**

- `OneToOneField` for these relations: would allow only one block per user, one day per block, and one exercise per day.
- A many-to-many field between `PlannedDay` and `Exercise`: the link needs its own data (sets, reps, weight, order), so it is a model of its own. `PlannedExercise` plays the role of the join table, with two foreign keys and extra fields.

**Why:** A user has many blocks over time, a block has several days, and a day has several exercises. One row of `PlannedExercise` refers to exactly one exercise. An exercise appearing in many plans is already covered by the foreign key seen from the other side.

## 12. Days are numbered within the cycle, not tied to weekdays

**Date:** 2026-11-05

**Decision:** `PlannedDay` stores its position in the cycle (day 1, day 2, …), not a day of the week.

**Why:** Users decide which days they train. The cycle is written for a given number of training days per week. The app may suggest how to spread them across the week, but it does not impose a schedule.

## 13. The plan stores targets; progression is computed from logged data

**Date:** 2026-11-05

**Decision:** `PlannedExercise` holds the planned targets only. It has no fields for previous reps or previous weight. Progression is computed by `services` from data the user logs during the block.

**Alternative considered:** Separate rows for every week of the block, with the progression written in advance.

**Why:** Nobody can predict in advance how a user will progress. Results that have already happened belong to the workout log (a separate model, planned for a later stage), for the same reason as decision 8: history must not be overwritten.

## 14. Field types for planned exercises

**Date:** 2026-11-05

**Decision:**

- **Reps** are a range, `reps_min` and `reps_max`, with no separate `reps` field. A fixed number of reps is a range where min equals max. The database enforces `reps_max >= reps_min` with a check constraint (see 18).
- **Weight** is a `DecimalField` with `max_digits=6` and `decimal_places=2`, and it is optional, because some exercises use body weight only. Two decimal places cover the smallest plates (1.25 kg). Four digits before the decimal point are needed to store 1000 kg, the highest realistic load (for example on a leg press).
- **Rest** is stored as a number of seconds in `rest_seconds`, not as a `TimeField`, which stores a time of day. The field cannot be called `break`, because that is a reserved word in Python.
- **Counts** (sets, reps, rest) use positive integer types, so negative values are impossible in the database.
- **Effort** has two optional fields, `rir` and `rpe`. RIR and RPE are two scales for the same thing (RPE ≈ 10 − RIR), and users can plan with whichever they prefer, or with neither. `rir` is a positive integer of at most 10. `rpe` is a `DecimalField` with `max_digits=3` and `decimal_places=1`, because RPE is commonly used in half steps (7.5, 8.5) and must be able to store 10.0. It is a decimal rather than a float for the same reason as weight.

**Why `DecimalField`:** A float stores numbers in binary, so many decimal fractions cannot be stored exactly. A decimal stores exactly the value that was entered. Weights go up in steps such as 1.25 kg or 2.5 kg and are summed in progression calculations, so exact values matter.

**Range:** `max_digits=6` alone would accept values up to 9999.99, so a check constraint limits weight to 0–1000 kg (see 18).

## 15. Block dates without redundant fields

**Date:** 2026-11-05

**Decision:** `TrainingBlock` stores `start_date` and `end_date`. The duration is derived from them as the `duration_days` property, which counts both the start and the end date (a block from Monday to Sunday lasts 7 days).

**Why:** Any one of the three can be calculated from the other two. Storing all three lets them drift apart, for example when a block is extended and only the end date is changed.

## 16. Only one active block per user

**Date:** 2026-11-05

**Decision:** A user can have many blocks, but only one of them can be active at a time. This is enforced in the database by a `UniqueConstraint` on `user` with `condition=Q(is_active=True)` (`training_block_one_active_per_user`). PostgreSQL builds it as a partial unique index that covers only active blocks, so any number of inactive blocks is allowed.

**Consequence:** switching the active block has to deactivate the old block before activating the new one, in a single transaction. In the opposite order, two blocks would be active for a moment and the constraint would reject the change.

**Alternative considered:** A one-to-one relation between the user and the block. It would forbid a second block altogether, while the goal is only to forbid a second *active* block.

## 17. Deletion behaviour

**Date:** 2026-11-05

**Decision:**

- Deleting a user deletes their blocks (`CASCADE`).
- Deleting a block deletes its days (`CASCADE`).
- Deleting a day deletes its planned exercises (`CASCADE`). A planned exercise has no meaning without its day.
- An `Exercise` from the library cannot be deleted while any plan uses it (`PROTECT`).

**Why `PROTECT`:** Exercises must not silently disappear from plans. That applies to the active block and to archived blocks, which are the user's training history.

**Open question:** Since a used exercise cannot be deleted, the library needs another way to retire exercises, for example an `is_active` flag on `Exercise`.

## 18. Plan rules are enforced by database constraints

**Date:** 2026-11-06

**Decision:** The rules a training plan must follow are check and unique constraints in `Meta.constraints`, enforced by PostgreSQL:

- `TrainingBlock`: one active block per user (16), and `end_date >= start_date`, so `duration_days` cannot be negative. A one-day block (start equals end) is allowed.
- `PlannedDay` and `PlannedExercise`: `position` is unique within the parent block or day.
- `PlannedExercise`: `reps_max >= reps_min`, `sets > 0`, `reps_min > 0`, `rpe` between 0 and 10, `rir` at most 10, and `weight` between 0 and 1000 kg.

Constraint names start with the model name (for example `planned_exercise_reps_min_gt_0`), because they must be unique across the whole database.

**Alternative considered:** Validators on the model fields or in forms only.

**Why:** Validators run only when something calls `full_clean()`, which `save()`, `objects.create()`, the shell, and raw SQL do not do. A constraint holds whichever way the data arrives, including the future LLM-generated blocks. Optional fields (`rpe`, `rir`, `weight`) need no extra `NULL` handling, because a `CHECK` constraint rejects only a false result, and a comparison with `NULL` is unknown, not false.

**Consequence:** Adding a constraint fails if existing rows already break it. Locally the data was fixed by hand before `migrate`. On a production database, a data migration (`RunPython`) that cleans up existing rows has to run before the migration that adds the constraint.

**Tests:** Each constraint has a test that expects `IntegrityError` and a test for the boundary value that must still pass (for example `reps_min == reps_max`, `rpe` of 0 and 10, `rpe=None`).

## 19. Test data comes from factory fixtures

**Date:** 2026-11-06

**Decision:** The root `conftest.py` provides factory fixtures (`make_user`, `make_profile`, `make_exercise`, `make_block`, `make_day`, `make_planned_exercise`). Each returns a function that takes field overrides as keyword arguments, fills in valid defaults, and creates a missing parent object through the parent's factory. A shared `itertools.count` counter keeps unique fields (`username`, `email`, `Exercise.name`) from colliding.

**Alternative considered:** Fixtures that each return one ready-made object.

**Why:** Many tests need two objects of the same kind with different values, for example two blocks of the same user, one active and one not. A factory gives that with two calls, without a new fixture for every case. Defaults always satisfy every constraint, so an `IntegrityError` in a test means a real problem, not a collision in test data. Tests that check a rule "within a parent" (positions, the active block) create the parent explicitly and pass it to every call, because a factory called without it builds a new parent each time.

## 20. Blocks are ordered newest first

**Date:** 2026-11-06

**Decision:** `TrainingBlock` has `ordering = ["-start_date", "-id"]`.

**Why:** Blocks are a training history, and the current or latest block is the one most often needed. `-id` breaks ties between blocks with the same start date, so the order is fully deterministic. `ordering` changes only the `ORDER BY` of queries, not the table, so its migration (`AlterModelOptions`) runs no SQL.

## 21. Choice fields have room to grow

**Date:** 2026-11-06

**Decision:** `Exercise.category` and `Profile.goal` have `max_length=20`.

**Why:** The longest existing values (`horizontal_push`, `general_fitness`) were exactly 15 characters, the previous limit. Any longer choice added later would have failed only when saved. The extra room costs nothing in PostgreSQL, where `varchar(n)` stores only the actual length.

## 22. Email rules are enforced by database constraints

**Date:** 2026-11-09

**Context:** Creating a user in the admin with `TEST@EXAMPLE.COM`, while `test@example.com` existed, ended in a 500 error from PostgreSQL instead of a form error. The database had a case-insensitive unique index, but the model had no `Meta.constraints`, so Django never validated the rule. The index came from a migration that had been applied locally and then disappeared from the repository (only its `.pyc` cache was left), so the database and the code were out of sync. Because the local data was only test data, the database was reset (`docker compose down -v`) and the rules were written properly.

**Decision:** `User.Meta.constraints` has `user_email_ci_unique` (a `UniqueConstraint` on `Lower("email")`, with the message "A user with that email already exists.") and `user_email_not_empty` (a `CheckConstraint` with `~Q(email="")`). The email field no longer has `unique=True`. `User.Meta` extends `AbstractUser.Meta`, so the inherited options (`verbose_name`) are kept.

**Alternatives considered:**

- Keeping `unique=True` next to the new constraint: two indexes for one rule, and an exact duplicate would show two error messages.
- A raw `CREATE UNIQUE INDEX` in a migration: the database enforces it, but Django does not know about it and cannot show a form error. This was the original bug.

**Why:** A constraint in `Meta` is enforced by the database and also validated by Django in model forms, so bad data is rejected with a readable message before it reaches the database. Because a constraint built on an expression is not tied to one field, the duplicate error appears as a non-field error (`NON_FIELD_ERRORS`), at the top of the form.

**Consequence:** Claude Code may no longer create, edit or apply migrations (see `CLAUDE.md`). Applied migrations are never edited by hand; only formatting changes by `ruff format` are accepted.

## 23. The admin uses a subclass of Django's UserAdmin

**Date:** 2026-11-09

**Decision:** `accounts/admin.py` registers a subclass of `django.contrib.auth.admin.UserAdmin` and adds `email` to `add_fieldsets`, copied from the installed Django version (it includes `usable_password`). `list_display` and `search_fields` already contain `email` in the base class.

**Alternative considered:** A plain `ModelAdmin`: its form would save the password as plain text instead of hashing it.

**Tests:** `accounts/tests/test_admin.py` uses the `admin_client` fixture: the add form has an email field, a valid POST redirects to the new user's change page and stores a hashed password, and a case-insensitive duplicate or an empty email re-renders the form with an error and creates no user.

## 24. The exercise library is a fixture with fixed primary keys

**Date:** 2026-11-09

**Decision:** `training/fixtures/exercises.json` holds the exercises of the current training block, loaded with `loaddata exercises`. Every entry has an explicit `pk`, so loading again updates the same rows. An exercise variant gets its own entry when its loads are not comparable with the base exercise (leg press with feet low or high, seated leg curl with one or two legs, dumbbell or cable lateral raise). A heavier and a lighter prescription of the same movement (hip thrust) is one exercise; the difference belongs to `PlannedExercise`.

**Alternative considered:** A data migration (`RunPython`): right for data that must exist on every database, including production. The library is still being shaped, so a fixture is enough for now.

**Known limitation:** `loaddata` does not call `full_clean()`, so a wrong `category` value (a label instead of the stored value) would load without an error. Only database constraints apply.

## 25. The training plan admin has two levels of inlines

**Date:** 2026-11-09

**Decision:** `TrainingBlockAdmin` shows days as a `TabularInline` with `show_change_link`, and `PlannedDayAdmin` shows exercises as a `TabularInline` with `autocomplete_fields` for the exercise. Inlines have `extra = 0`. List views use `list_select_related` for the foreign keys they display, and `ProfileAdmin` uses it for `user`, because `Profile.__str__` reads `user.username`.

**Alternative considered:** Nested inlines (exercises inside days inside a block) through a third-party package: Django does not support them, and a dependency only for the admin is not worth it.

**How it was made:** The admin configuration was generated by Claude Code from a written specification, then reviewed line by line and tested by hand in the browser before committing.

## 26. Workout sessions belong to the user, not to the plan

**Date:** 2026-11-11

**Decision:** `WorkoutSession` has its own `user` foreign key with `on_delete=CASCADE`, and an optional `planned_day` (`null=True`, `on_delete=SET_NULL`). The session time is stored only in `started_at` (default `timezone.now`); there is no separate `date` field. `finished_at` is optional (`null=True, blank=True`), because a session in progress has not finished yet. `notes` is a `TextField(blank=True)` without `null=True`, like the other text fields, so "no notes" has a single representation (`""`). Sessions are ordered newest first (`-started_at`, `-id`), the same pattern as blocks (entry 20).

**Alternative considered:** Deriving the owner through `planned_day.block.user`, with `PROTECT` on `planned_day` to keep the history. Deleting a user cascades to blocks and days, and `PROTECT` on the session would stop that cascade with a `ProtectedError`, so an account with any logged workout could never be deleted. It would also make a session without a plan impossible (it would have no owner), and every "my sessions" query would need three joins.

**Why:** Deleting an account must delete all of its data. Deleting an old block must not delete the workout history: the sessions only lose their link to the plan. A nullable `planned_day` also allows logging a workout outside the plan. A single `started_at` keeps the date and the time from disagreeing.

## 27. A logged set records the exercise done and, optionally, the planned one

**Date:** 2026-11-11

**Decision:** `SetLog.exercise` is required (`on_delete=PROTECT`). `SetLog.planned_exercise` is optional (`null=True`, `on_delete=SET_NULL`).

**Why:** The exercise that was actually done is always known. The link to the plan can be missing: when an exercise is swapped (for example, the planned equipment is taken) or when an exercise is added outside the plan. Progression is computed from `exercise`, so it stays correct after swaps. Editing the plan does not delete history (`SET_NULL`), and an exercise with logged sets cannot be deleted from the library (`PROTECT`, as for plans in entry 17).

**Ordering:** sets are ordered by `id`, which is the order they were logged, so a session reads in the order it was done. Ordering by `exercise` was rejected: `Exercise` has no `ordering`, so it would sort by the exercise's primary key in the library fixture, not by when the exercise was done.

**Known limitation:** the database cannot check that `planned_exercise` belongs to the session's `planned_day`, or that the session and the plan belong to the same user, because a `CHECK` constraint cannot read other tables. This will be checked by the service function that logs a set, with tests.

## 28. Workout log rules are enforced by database constraints

**Date:** 2026-11-11

**Decision:**

- `set_number` is unique per session and exercise (`UniqueConstraint` on `session`, `exercise`, `set_number`).
- `set_number > 0` and `reps > 0` (`PositiveSmallIntegerField` alone allows 0).
- `weight` is required and between 0 and 1000, the same range as `PlannedExercise`. Bodyweight exercises are logged with a weight of 0. (In `PlannedExercise` the weight is optional, because a plan may leave the load open; a logged set always has a known load.)
- `rir <= 10` (and not negative), the same range as `PlannedExercise`, so planned and logged values can be compared.
- `finished_at >= started_at`. The condition has no `finished_at__isnull=True` part on purpose: a `CHECK` whose result is NULL passes in PostgreSQL, and Django mirrors this when it validates model forms, so a session in progress is accepted.

**Why:** As in entries 18 and 22, the rules live in the database, so every way of writing data (admin, HTMX views, shell) is checked, and Django validates them in model forms with a readable error.

## 29. Body measurements are a dated model owned by the user

**Date:** 2026-11-11

**Decision:**

- `Measurement` has a foreign key to the user, not to `Profile`.
- `date` is the only required field (default `timezone.localdate`, which returns a `date`, not a `datetime`), with a `UniqueConstraint` on `user` and `date` (one measurement per day).
- All measurement fields are optional, but a `CheckConstraint` requires at least one of them to be filled.
- Body weight in kg, body fat in % (between 0 and 100), muscle mass in kg (not negative). The field is named `body_weight`, not `weight`, because `weight` already means the load in `PlannedExercise` and `SetLog`.
- Circumferences in cm as `Decimal` with one decimal place: calf, thigh, hips/glutes, belly, waist, under-bust, chest/bust, arm. Limbs are measured on one side only.
- Height is stable data, so it belongs on `Profile` (`height_cm`), not on `Measurement`. It is optional (`null=True, blank=True`): profiles already exist, and height is filled in during onboarding.
- Measurements are ordered newest first (`-date`, `-id`).
- No fields depend on sex: every field is available to every user, and fields that don't apply stay empty.

**Alternative considered:** A foreign key to `Profile`. Blocks and sessions already belong to the user, so one ownership pattern across the app is simpler, and measurements do not depend on onboarding being finished.

**Why:** Not everyone measures everything, and body fat or muscle mass need a special scale, so the user decides what to fill in. A row with only a date carries no information, so it is rejected. Measuring one side keeps the form short and the values comparable over time.

## 30. The application time zone is Europe/Warsaw

**Date:** 2026-11-11

**Decision:** `TIME_ZONE = "Europe/Warsaw"` (it was `"UTC"`). `USE_TZ` stays `True`.

**Why:** With `TIME_ZONE = "UTC"`, Django's "now" and "today" (`timezone.localtime`, `timezone.localdate`, and the conversion of a `datetime` to a `DateField`) were in UTC, so a measurement taken just after midnight would get the previous day's date, and session times were displayed one or two hours off. Datetimes are still stored in the database in UTC; only the meaning of local time and how it is displayed change. This needs no migration.

**Known limitation:** one time zone for the whole application. When the app has users in other time zones, the time zone will be stored per user and activated in middleware.

## 31. The workout log admin

**Date:** 2026-11-12

**Decision:** `WorkoutSessionAdmin` shows the sets as a `TabularInline` (`SetLogInline`, `extra = 0`), lists sessions with `started_at`, `user`, `planned_day`, `finished_at` and a set count, and filters them by date (`list_filter` and `date_hierarchy`). The set count comes from `annotate(Count("sets"))` in `get_queryset`, so the whole list takes one query instead of one per row, and the column can be sorted. `MeasurementAdmin` lists measurements by date and groups the form into "Body composition" and "Circumferences (cm)". Every foreign key shown in a list is in `list_select_related`.

In the inline, `exercise` uses `autocomplete_fields` (`ExerciseAdmin` already has `search_fields`). `planned_exercise` on the set and `planned_day` on the session use `raw_id_fields`: a plain select would list the planned exercises and days of every user and every block, and their `__str__` is only a name, so the options would be ambiguous.

**Known limitation:** `PlannedExercise` has no admin of its own, so its raw ID field has no lookup popup, and the admin cannot narrow the planned exercises to the chosen `planned_day` (Django admin has no dependent selects). In the admin, a set is logged with `exercise` only and `planned_exercise` stays empty. The HTMX logging view will set `planned_exercise` itself, because it knows which planned exercise the set is for. If the admin ever needs it, the fix is a `PlannedExerciseAdmin` with `search_fields` plus a `PlannedExercise.__str__` that includes the day.

**How it was made:** The admin configuration was generated by Claude Code from a written specification, then reviewed line by line and tested by hand in the browser before committing.

## 32. How the workout log models are tested

**Date:** 2026-11-12

**Decision:** The root `conftest.py` has three more factories, `make_session`, `make_set_log` and `make_measurement`, built the same way as the others (entry 19). `make_set_log` takes `set_number` from the shared counter, so two sets in the same session and exercise never collide by accident. Weights are passed as `Decimal("...")` strings, never floats, and measurement dates come from `timezone.localdate()`. A smoke test (`test_factories_create_valid_objects`) creates one object of each kind with the defaults plus two sets in one session and calls `full_clean()` on all of them, so a broken default shows up there and not as a false pass in a test that expects an `IntegrityError`.

Every constraint from entries 28 and 29 has a test in `training/tests/test_session_constraints.py`:

- Ranges are tested on both sides of each edge: the edge values pass (body fat 0 and 100, weight 0 and 1000, RIR 0 and 10, muscle mass 0) and the first value outside fails (-1 and 101, -1 and 1001, -1 and 11, -1). The failing values use `@pytest.mark.parametrize`, so each one runs in its own test and its own transaction. Inside `pytest.raises(IntegrityError)` there is only the one call that must fail; a second call after it would never run.
- `finished_at` is tested with no end, an end equal to the start and an end one hour later (all pass), and an end one minute before the start (fails). The equal case pins the decision that the constraint is `>=`, not `>`.
- "At least one value" is tested for every measurement field on its own, with `body_weight=None`, so the test cannot pass because of the factory's default weight.

`on_delete` behaviour is tested in `training/tests/test_sessions_on_delete.py`: deleting a block keeps its sessions and sets their `planned_day` to `None` while the days go with the block; deleting a user deletes their sessions, sets and measurements but not the shared exercise; deleting an exercise that a logged set uses raises `ProtectedError` and leaves both rows in place; and deleting one user leaves another user's sessions and measurements untouched.

**Why:** A constraint test that cannot fail gives false confidence, and the boundary values are where a wrong `gt`/`gte` hides. Two lessons about deletes are now the rule for these tests:

- Results of a delete are checked in the database (`Model.objects.filter(pk=...).exists()`), not on objects held in variables. A deleted object still exists in Python, and a related object needs `refresh_from_db()` to see a `SET_NULL`.
- `Model.delete()` sets the deleted instance's `pk` to `None`, so `filter(pk=obj.pk)` after deleting `obj` becomes `filter(pk=None)` and is always empty. The primary key is saved in a variable before the delete. Objects removed by the cascade keep their `pk`, because Django deletes its own copies of them.

`ProtectedError` needs no `transaction.atomic()`: Django raises it while collecting related objects, before any SQL is sent, so the transaction stays usable. An `IntegrityError` comes from PostgreSQL and leaves the transaction broken.

## 33. Excluded exercises will be suggested by the AI, not chosen during onboarding

**Date:** 2026-11-15

**Decision:** The onboarding form does not ask for excluded exercises. Its fields are `sex`, `date_of_birth`, `goal`, `level` and `height_cm`. `Profile.excluded_exercises` stays in the model (it is `blank=True`, so an empty list is valid) and is filled in later by the AI feature: the user describes their goal and their injuries or limitations in their own words, the LLM proposes which exercises to exclude, the app shows the proposal, and the user either accepts it or removes exercises from the list in their settings. Until then, exclusions can be set by hand in the admin.

`create_profile` (`training/services.py`) already supports both flows: `excluded_exercises` defaults to an empty tuple, so onboarding calls it without exclusions, and the AI flow will pass the accepted list through the same function. It defaults to `()` rather than `[]` or `set()`, because a default argument is created once and a mutable one would be shared between calls.

**Why:** A new user does not know which exercises to avoid with, for example, a shoulder injury, but they can describe the injury. Asking them to pick from the exercise library would give worse data than letting the model propose exclusions and letting the user confirm them. This also follows the rule for the whole app: the LLM proposes, code validates, and the user accepts.

**Deferred:** There is no field for the user's description of injuries or limitations yet. It will be added together with the AI feature (for example `Profile.limitations = TextField(blank=True)`). With one user, asking existing users to fill it in later costs nothing, and adding it now would be a migration for data nothing reads yet.

**Before the AI feature is enabled:**

- Injuries are health data, a special category under GDPR (Article 9). Sending them to an LLM provider needs the user's explicit consent, and only the data the request needs should be sent.
- The model's proposal must be validated in code: every proposed exercise must exist in the `Exercise` library, and anything else is rejected rather than guessed.
- If the settings page needs to show where an exclusion came from (AI or the user) and why (for example "shoulder"), a plain M2M cannot store that. That would mean switching `excluded_exercises` to a `through` model, which is possible later with a migration.

**Alternative considered:** A multi-select of exercises in the onboarding form. Rejected for the reason above, and because a long list of exercises makes onboarding on a phone slow.

## 34. Login and logout use Django's built-in views on two explicit paths

**Date:** 2026-11-13

**Decision:** `accounts/urls.py` routes only `login/` (`LoginView` with `redirect_authenticated_user=True`) and `logout/` (`LogoutView`), under the `accounts` namespace. Every URL in the project is reversed by its namespaced name (`accounts:login`, `training:home`), and the `LOGIN_URL`, `LOGIN_REDIRECT_URL` and `LOGOUT_REDIRECT_URL` settings use these names too, not hard-coded paths, so changing a prefix cannot silently break them. Logout is a POST form with `{% csrf_token %}` in `base.html`, because `LogoutView` accepts only POST; a GET returns 405 and keeps the user logged in.

**Why:** `include("django.contrib.auth.urls")` would also publish password change and password reset. Password reset sends email, which is not configured yet (see `DEPLOY.md`), and its pages would fall back to the admin's templates. Only what works and is tested is exposed; password reset will be added together with a real email backend.

`redirect_authenticated_user=True` sends a logged-in user who opens the login page (for example from a bookmark on a phone) straight to the home page. `LoginView` follows `?next=` only to URLs on the same host (`url_has_allowed_host_and_scheme`), so a link like `?next=https://evil.com/` cannot be used as an open redirect; a test pins this.

**Open question:** Users log in with `username`, although the email is required and unique regardless of letter case. Logging in with the email may suit a phone app better and would need a custom authentication backend.

## 35. Registration creates only the user; the profile is created in onboarding

**Date:** 2026-11-14

**Decision:** The `register` view in `accounts` uses `RegisterForm` (a `UserCreationForm` subclass with `username` and `email`), logs the new user in with `login()` and redirects to `training:home`. It does not create a `Profile`. `home` sends every user without a profile to `training:onboarding`, so a new user lands there automatically.

`RegisterForm.clean_email` strips the address and rejects duplicates with `email__iexact`. The `user_email_ci_unique` constraint would reject them anyway, but because it is an expression constraint, a model form reports it as a non-field error above the form. `clean_email` attaches the error to the email field; the constraint stays as the last line of defence.

**Why:** `accounts` must not depend on `training` (that is why `Profile` lives in `training`), and a profile needs real data, because `goal`, `level` and `sex` have no defaults on purpose. Creating it at registration would mean either importing from `training` or saving invented values. Redirecting by URL name is only a string, so `accounts` still imports nothing from `training`.

**Note:** `UserCreationForm.save()` does not call `EmailRequiredUserManager.create_user()`; it sets the password and calls `save()`. On this path, a missing email is stopped by the required form field and the `user_email_not_empty` constraint, not by the manager.

## 36. Profile.sex

**Date:** 2026-11-15

**Decision:** `Profile.sex` is a required `CharField` with `TextChoices` (`female`, `male`), `max_length=6`, and no default, like `goal` and `level`. It is stable data used to fit training plans, so it belongs on `Profile`, next to `date_of_birth`. Decision 29 still holds: measurement fields do not depend on sex.

**Migrations:** `0006` added the field. Profiles already existed in the local database, so `makemigrations` asked for a one-off default (`"female"`, `preserve_default=False`): it filled the existing rows only, and the model has no default. With real users this would not be acceptable, because their sex cannot be guessed; the field would have to be nullable first and filled in through onboarding.

**Mistake and fix:** The first version had value and label swapped (`FEMALE = "Female", "woman"`). The value is what is stored and sent by forms, so the rows filled with `"female"` by `0006` were outside the allowed choices, and forms rejected `"female"`. The values were changed to lowercase (`"female"`, `"male"`), which made the existing rows valid again without a data migration; `0007` only records the new `choices`. `0006` was not edited, because it had already been committed and applied. A form test (`test_sex_not_in_choices_rejected`) rejects `"Female"` and `"Male"`, so the swap cannot come back unnoticed.

## 37. Onboarding creates the profile through a service function

**Date:** 2026-11-15

**Decision:** The `onboarding` view (`@login_required`) validates `ProfileForm` and calls `create_profile(request.user, **form.cleaned_data)` from `training/services.py`, not `form.save()`. The form's field names match the service's keyword arguments, which is what makes `**form.cleaned_data` work. A user who already has a profile is redirected to `home` on both GET and POST, so a second POST cannot reach `create_profile` and fail with an `IntegrityError` from the one-to-one field.

`create_profile` takes keyword-only arguments, creates the profile and then sets `excluded_exercises`, inside `@transaction.atomic`: the M2M rows are written by a separate query after the profile exists, and a failure there must not leave a profile behind. `has_profile(user)` (`Profile.objects.filter(user=user).exists()`) is the single check used by `home` and `onboarding`.

`ProfileForm` validates the age (16 to 110, computed from `timezone.localdate()` with the birthday taken into account) and the height (50 to 280 cm, empty allowed) in `clean_date_of_birth` and `clean_height_cm`. The limits are module constants, also used by the widgets and the tests. These checks live in the form only; the database has no constraints for them.

**Why a service:** A profile will be created from more than one place (onboarding now; the AI flow from decision 33, maybe the admin or a management command later). With one function, the way a profile is created, including the transaction and the exclusions, is written once. The view only translates HTTP into a call. `exists()` was chosen over `hasattr(user, "profile")` because it states what it checks; `hasattr` works only because Django's `RelatedObjectDoesNotExist` subclasses `AttributeError`, and no view reads `user.profile` afterwards, so its caching gives nothing.

## 38. How authentication and onboarding are tested

**Date:** 2026-11-17

**Decision:** Five test files cover this part:

- `training/tests/test_profile_form.py`: the form alone, without HTTP. An autouse fixture replaces `timezone.localdate` with a fixed date through `monkeypatch`, so the age limits are tested on exact dates (the birthday today passes, tomorrow fails) and the tests do not depend on the day they run.
- `training/tests/test_profile_services.py`: `create_profile` and `has_profile` called directly. Saved values are read back from the database. The exclusions test creates three exercises and passes two, so it fails if the service excludes everything. Rollback is tested by passing a generator that raises when `.set()` reads it: the profile has been created by then, and the test checks that it is gone. The service's `atomic` becomes a savepoint inside the test's transaction, so the database can still be queried after the error.
- `accounts/tests/test_register.py`: the registration view through the test client, including duplicate emails in different letter case (error on the email field, no new user, nobody logged in).
- `accounts/tests/test_auth_views.py`: the login and logout configuration: redirects from the settings, `?next=` to the same site and to another site, `redirect_authenticated_user`, and logout by POST (logs out) and GET (405, still logged in).
- `training/tests/test_onboarding_views.py`: who is sent where by `home` and `onboarding`, the form's fields (no `excluded_exercises`), and a POST from a user who already has a profile, which must redirect and leave the existing data unchanged.

`assertRedirects` uses `fetch_redirect_response=False` when the target redirects again (for example `home` for a user without a profile), because by default it requires the target to return 200. Files in `accounts` import nothing from `training`.

**Why:** Redirects and duplicate checks are the easiest things to break silently when views change, and age limits are only correct if they are tested on the exact boundary dates. As in decision 32, each test was checked by breaking the code on purpose and seeing it fail.

## 39. Which planned day comes next: `next_planned_day(user)`

**Date:** 2026-11-17

**Decision:** `next_planned_day(user)` in `training/services.py` returns the `PlannedDay` the user should do next, or `None`. The next day follows the order of the cycle, not the calendar: a missed day is not skipped, it waits for its turn.

- **No active block, or an active block with no days:** returns `None`. Having no plan is a normal state, not an error, because workouts outside a plan are allowed (entry 26). Raising an exception would force every caller to catch it.
- **No sessions in the active block yet:** returns the day with the lowest `position`. The plan always starts from the beginning.
- **After the last session:** returns the day with the lowest `position` greater than the position of the last session's day. If there is none, the cycle wraps around to the day with the lowest `position`. The cycle repeats until the block is no longer active; ending a block is not this service's job.
- **Gaps in positions:** `position` is unique within a block (entry 18), but nothing prevents gaps (deleting day 2 from 1–2–3–4 leaves 1–3–4). The query looks for the lowest greater position instead of computing `position + 1`, so a gap needs no extra handling and positions never have to be renumbered.
- **Off-plan sessions are ignored:** sessions are filtered by `user` and `planned_day__training_block` = the active block. A session with `planned_day = NULL` belongs to no block, so the filter leaves it out without a separate check, and an off-plan workout does not move the cycle. The same filter leaves out sessions from earlier blocks, so after a new block is activated, its first suggested day is its first day, whatever was done last in the old block.
- **An unfinished session (`finished_at` is `NULL`):** returns that session's day, because it has to be finished first. The rule that a user can have only one unfinished session at a time is enforced when a session is started (`start_session`).
- **Only the user's own sessions count:** filtering by `user` comes first. A session's `planned_day` is not checked against its owner in the database (entry 27), so the service never relies on the block alone.
- **"The last session"** is the first one in the model's ordering (`-started_at`, `-id`, entry 26), so two sessions with the same start time still give one answer.
- **Queries:** at most four (the active block, its first day, the last session with its day through `select_related("planned_day")`, and the next day). The next day is looked up in the active block, not through the last session's day.

**Why a service:** the same question is asked by the "today's workout" view, by `start_session`, by the API (week 4) and later by the AI plan generator. Kept in one function, the logic is written once and is tested without HTTP; the view only displays the result.

**Tests:** one test per rule above: no active block; an active block without days; no sessions (first day); the basic case (day 1 → day 2); wrap-around (last day → first day); a gap in positions (1, 3, 4: after day 1 comes day 3); an off-plan session after a planned one (the cycle is counted from the planned one); an unfinished session (its own day is returned); another user's sessions do not change the result. The other user's session points to a day of the first user's block and is newer, because only that setup fails without the filter by `user`: a session in the other user's own block would already be left out by the block filter.

The tests are in `training/tests/test_next_planned_day.py`. Two fixtures were added to the root `conftest.py`: `cycle` (a user, an active block and days at positions 1, 2 and 3) and `make_finished_session` (a function with keyword-only `user`, `planned_day` and `days_ago` that creates a session finished one hour after it started). `make_session` leaves `finished_at` empty, so a session from it counts as unfinished; tests that need a finished session use `make_finished_session`. As in entry 38, every test was checked by breaking the code on purpose (for example `position__gte` instead of `position__gt`, `position + 1`, no filter by `user`) and seeing it fail.

**Deferred:**

- A database constraint for "one unfinished session per user": `UniqueConstraint(fields=["user"], condition=Q(finished_at__isnull=True))`, the same partial unique index pattern as entry 16. To be decided together with `start_session`. Decided in entry 41.
- An unfinished off-plan session is not seen by this service, because the block filter leaves it out, so the service still suggests the next planned day. `start_session` must check for any unfinished session of the user, not only those in the active block.
- A session that is never finished blocks starting a new one. Possible fixes (a "finish workout" action, closing sessions automatically after a few hours) are left for later.

## 40. The "today's workout" view

**Date:** 2026-11-23

**Decision:** A `today` view (`training:today`, path `today/` under the `trainings/` prefix, so `/trainings/today/`) is the user's start page. It replaces `home`: `LOGIN_REDIRECT_URL`, the redirects after registration and onboarding, and the brand link in `base.html` all point to `training:today`. Like `home` before it, the view is `@login_required` and sends a user without a profile to `training:onboarding`, so a user who stopped in the middle of onboarding is sent back there at the next login.

The view shows exactly one of three states, checked in this order:

1. **An unfinished session exists** → "In progress" with that session and two buttons, Finish and Continue.
2. **Otherwise `next_planned_day(user)` returns a day** → that day with its exercises in `position` order.
3. **Otherwise (`None`)** → an empty state ("You have no active plan"). `None` covers both "no active block" and "an active block with no days" (entry 39), so one message is enough.

The template gets two context keys, session and day; at most one of them is set. The contract is written in the view's docstring and enforced by training/tests/test_today_view.py, where every state test checks both keys.

- **Why a separate selector `unfinished_session(user)`:** a session must be finished before the next one is started. `next_planned_day` does not see an unfinished off-plan session (entry 39, deferred), so a view built on it alone would offer the next planned day while an old session is still open. `unfinished_session(user)` returns the user's unfinished session (`finished_at` is `NULL`), on-plan or off-plan, or `None`, filtered by `user` first. It uses `.first()` with the model's ordering (`-started_at`, `-id`), so it gives one answer even before the database guarantees there is at most one.
- **Finish and Continue are not wired yet:** they are rendered in the template only. They will be connected with `finish_session` and the session view (25.11).
- **Exercises of a day come from `days_with_exercises(user)`:** it returns a queryset of all the user's days (plural name on purpose) with `select_related("training_block")` and a `Prefetch` of `exercises` ordered by `position` with `select_related("exercise")`. Returning a queryset instead of one day lets every view take a day through `get_object_or_404(days_with_exercises(request.user), pk=...)`, so ownership is part of the query.
- **Queries**: unfinished_session uses select_related("planned_day"), because the "In progress" state shows the day's name; the FK is nullable, so Django uses a LEFT OUTER JOIN and an off-plan session is still found. When there is no session, the day from next_planned_day is fetched again through days_with_exercises(user).get(pk=day.pk): one more query for the day, but its exercises come in one prefetch query, already ordered by position and with their Exercise, so the template's loop makes no queries of its own.
- **Where the 404 is tested:** `today` takes no `pk` and reads everything from `request.user`, so it cannot return 404 for another user's object. A small `day_detail(pk)` view (`training:day_detail`, `days/<int:pk>/`) uses `days_with_exercises(request.user)` and returns 404 for a day of another user's block.
day_detail has one context key, day, and never renders without it (404 instead). It does not check for a profile: a user without one has no days, so they get 404 anyway, and the extra check would be code without a case. Days from inactive blocks are included, because they are the user's own history; training/tests/test_day_detail_view.py covers this.

**Why:** the start page should answer "what do I do now?" without a click, and an open session must never be hidden behind a new suggestion. Keeping the three-state order in one place, with the logic in services and selectors, means `start_session` (24.11) and the API can ask the same questions.

**Deferred:**

- Whether "at most one unfinished session per user" is also enforced in the database with the partial `UniqueConstraint` from entry 39. To be decided on 24.11 with `start_session`. Decided in entry 41.
- A session that is forgotten for days still blocks a new one; closing it automatically stays open (entry 39).

## 41. Starting a workout session: `start_session(user)` and one unfinished session per user

**Date:** 2026-11-24

**Decision:** A user can have at most one unfinished session (`finished_at` is `NULL`) at a time, on-plan or off-plan. The rule is enforced in two layers.

- **Database:** a `UniqueConstraint` on `user` with `condition=Q(finished_at__isnull=True)` (`workout_session_one_unfinished_per_user`, migration `0008`), the same pattern as the one active block per user in entry 16. PostgreSQL cannot put a `WHERE` on a table constraint, so it builds a partial unique index (`CREATE UNIQUE INDEX ... ON ("user_id") WHERE "finished_at" IS NULL`). Only unfinished sessions are in that index, so it holds at most one row per user, however long the workout history grows.
- **Service:** `start_session(user)` in `training/services.py` returns a `(session, created)` tuple, like `get_or_create`:
  1. It checks `unfinished_session(user)` first, before the plan is consulted. If there is an open session, it returns `(that_session, False)` and creates nothing, so the start button also works as "continue".
  2. Otherwise it creates a session with `planned_day = next_planned_day(user)`; `started_at` comes from the model default.
  3. If `next_planned_day` returns `None` (no active block, or an active block with no days, entry 39), the new session is off-plan (`planned_day = NULL`). Off-plan workouts are allowed (entry 26), and having no plan is a normal state, not an error.

**Double submit and concurrency:** the check and the insert are two separate steps, so two requests (a double tap on the phone) can both pass the check. `transaction.atomic()` alone does not prevent that: under PostgreSQL's default READ COMMITTED isolation the second transaction does not see the first one's uncommitted row, and `select_for_update()` cannot lock a row that does not exist yet. The partial unique index is what rejects the second insert.

- The service wraps only the `create` in an inner `transaction.atomic()` and catches `IntegrityError` outside that block. It then fetches the open session with `WorkoutSession.objects.get(user=user, finished_at__isnull=True)` and returns `(session, False)`, so a double submit behaves like a single one.
- **Why the inner `atomic`:** after an `IntegrityError`, PostgreSQL marks the current transaction as aborted and rejects every further query. The inner `atomic` creates a savepoint, and Django rolls back only to it, so the outer transaction stays usable. Without it the code would work by accident in autocommit mode, but inside any outer transaction (every pytest-django test, `ATOMIC_REQUESTS`, a caller's own `atomic`) the `.get` would raise `TransactionManagementError`. The race test was checked this way: removing the inner `atomic` makes it fail with exactly that error.
- **Why `.get` and not the selector:** after the error the open session must exist, and `.get` raises loudly if it does not. The race test also replaces the selector, so calling it again would hide the case being tested.
- **Why a broad `except IntegrityError`:** the only other integrity error this insert can hit is a foreign key failure (the user deleted in the meantime). Then `.get` raises `DoesNotExist`, so nothing is swallowed silently.

**Alternatives considered:**

- A check in the service only: misses concurrent requests.
- `select_for_update()` on the user's row to serialize session starts: it would work, but it protects only the code that remembers to take the lock. The constraint protects every path: views, the API, the admin and the shell.
- Raising an exception when a session is already open: the view would have to handle it, while returning the open session gives one simple flow (start → redirect to `today`, which shows "In progress").
- Raising an exception when there is no plan: rejected for the same reasons as returning `None` in entry 39.
- Catching only this constraint by checking `e.__cause__.diag.constraint_name`: unnecessary, see the broad `except` above.

**Tests:** `training/tests/test_session_constraints.py` covers the constraint: a second unfinished session of the same user raises `IntegrityError`; another user's unfinished session, a finished session with an unfinished one, and two finished sessions are all allowed. `training/tests/test_start_session.py` has one test per rule: the first session starts at day 1; after a finished day 1 comes day 2; an open on-plan session is returned; an open off-plan session is returned even when a block is active; another user's open session does not block; without an active block an off-plan session is created; without a block an open off-plan session is still returned instead of a new one. The race test arranges an open session and uses `monkeypatch` to make `training.services.unfinished_session` return `None`, so the insert hits the constraint, and checks that the existing session comes back with `created=False`. Tests that must not create anything also count the sessions in the database, so they check the service's contract even without the constraint. Since the constraint, a second `make_session(user=u)` for the same user raises `IntegrityError`; tests that need past workouts use `make_finished_session`. As in entry 39, every test was checked by breaking the code on purpose (no early check, the check moved after `next_planned_day`, `planned_day__isnull=False` or no `user` filter in the selector, no inner `atomic`) and seeing it fail.

**Deferred:**

- Starting an off-plan workout on purpose while a block is active. For now an off-plan session is created only when there is no plan.
- A start button in the empty state of `today` (entry 40), so a user without a plan can start an off-plan session. It comes with the session views on 25.11, together with `finish_session` and the POST view that calls `start_session`.
- A session that is never finished still blocks a new one (entry 39).

## 42. Logging sets and finishing a session: `log_set` and `finish_session`

**Date:** 2026-11-27

**Decision:** two services in `training/services.py` complete the workout flow started in entry 41. Both take the acting `user` explicitly, check ownership themselves, and return a `(object, created)` tuple like `start_session`, so a double submit is reported as `created=False` instead of an error. Errors are raised as plain exceptions from `training/exceptions.py` (`SetLogError`, `FinishSessionError`); the views will turn them into form errors.

**`log_set(user, session, *, exercise, weight, reps, planned_exercise=None)`:**

- **Checks, in this order:** the session belongs to `user` (`session.user_id != user.id`), then a given `planned_exercise` belongs to the session's planned day (`planned_exercise.planned_day_id != session.planned_day_id`). Both compare `_id` fields, so they cost no queries. Ownership comes first, so another user never learns anything about a session that is not theirs. These are the two rules the database cannot enforce (entry 29).
- **The plan's owner is checked indirectly.** Once the session belongs to `user` and the planned exercise belongs to the session's day, a planned exercise from another user's plan is rejected by the day rule, so no separate check is needed.
- **Off-plan sessions** (`planned_day = NULL`) accept sets without a `planned_exercise` and reject sets with one. The same day rule covers this, because `None` never equals a day's id.
- **Exercise swaps:** `exercise` may differ from `planned_exercise.exercise` (for example when a machine is taken). The set keeps the planned exercise it replaces, so progress per plan item stays readable. There is deliberately no equality check.
- **Finished sessions accept sets** and `finished_at` is not changed. This prepares for editing a past workout; the edit view does not exist yet, and `today` shows no set form for a finished session.
- **Set numbers are assigned by the service** as the highest existing number + 1 (`Max("set_number")`, `0` when there are none), counted per session **and exercise**, matching the constraint `set_log_set_number_unique_per_session_exercise`. A swapped-in exercise therefore starts at set 1. `Max` and not `count()`: once sets can be deleted, `count() + 1` would hit an existing number (sets 1 and 3 → 3) and every further set of that exercise would fail. The calculation is the module-level helper `_next_set_number`, so the race test can replace it.

**Double submit in `log_set`:** two requests compute the same number, and the unique constraint rejects the second insert. As in entry 41, only the `create` is wrapped in an inner `transaction.atomic()` and `IntegrityError` is caught outside it. The number is computed once before the `try`, and the `except` looks up the set with exactly that number and returns `(existing, False)`, so the first request wins. **Known cost:** if the second request carried different `weight` or `reps`, they are silently dropped; for a double tap by one user that is acceptable.

- **`.filter(...).first()` and a bare `raise` instead of `.get()`** (unlike entry 41): `SetLog` has more constraints (`reps > 0`, `weight` between 0 and 1000), and they raise `IntegrityError` too. With `.get()` an invalid value would surface as a misleading `SetLog.DoesNotExist`. Now an existing set is returned only when the race really happened, and every other integrity error is re-raised unchanged. Forms validate these values first, but the service must stay correct when it is called directly, for example from the API.

**`finish_session(user, session)`:**

- **Checks, in this order:** ownership, then that the session has at least one set (`session.sets.exists()`). An empty workout must not move the plan's cycle forward (entry 39). Ownership is an explicit check and not only a filter in the update: with only a filter, another user's session would update 0 rows and look like the no-op below instead of raising.
- **Finishing twice is a no-op** (`created=False`, `finished_at` unchanged), not an error: a double tap sends the same request twice, and the first one is the right one.
- **A conditional `UPDATE` instead of check-then-`save()`:** `WorkoutSession.objects.filter(pk=..., finished_at__isnull=True).update(finished_at=timezone.now())`. The database does the check and the write in one statement, so two concurrent requests cannot both finish the session, and the second one cannot overwrite the time with a later one. `update()` returns the number of changed rows (`1` = finished now, `0` = already finished) and bypasses `save()`, so the service calls `refresh_from_db()` before returning the session. No test can force this choice, because the race needs two connections; it is a design decision.
- **Two races, two tools:** inserting a row (`log_set`, `start_session`) relies on a unique constraint and `IntegrityError` caught around an inner `atomic`; changing a row (`finish_session`) relies on a conditional `UPDATE`.

**Alternatives considered:**

- Raising an error on a duplicate set or a second finish: the view would have to handle a case that is not a user mistake.
- Retrying the insert with the next number after `IntegrityError`: a double tap would then log the same set twice.
- Rejecting sets for finished sessions: simpler today, but would have to be undone for the edit view.
- Allowing a session without sets to be finished: an accidental start would then move the cycle forward.

**Tests:** `training/tests/test_log_set.py` uses the `plan_session` fixture (a session on day 1 of `cycle`, a planned exercise on day 1 and on day 2, and an extra exercise) and a local `off_plan` fixture (an off-plan session of `other_user` and a planned exercise from that user's own plan). One test per rule: a valid set, a swapped exercise, the second set gets number 2, a gap (sets 1 and 3 → 4), numbering per exercise, a planned exercise from another day, another user's session, a finished session, off-plan with and without a planned exercise, the race (the existing set is returned, with the first request's weight), and another `IntegrityError` (`reps=0`) that is not swallowed. Error tests use `pytest.raises(..., match=...)` around one call, because several rules raise the same exception, and count the sets afterwards. `training/tests/test_finish_session.py`: a session with a set is finished; an integration test (`start_session` → `log_set` → `finish_session` → `next_planned_day` returns day 2); finishing twice keeps the first `finished_at`; a session without sets and another user's session raise and stay unfinished. Every test was checked by breaking the code on purpose (the planned-day rule, the ownership checks, `Max` → `count()`, `exercise` removed from the numbering filter, the inner `atomic`, the re-raise, `finished_at__isnull`, the sets check, `refresh_from_db`) and seeing the right test fail. Test 7b of `log_set` and tests 3–5 of `finish_session` were written by Claude and reviewed by the author.

**Deferred:**

- `cancel_session`: deleting an unfinished session without sets, planned for next week. Until then, a workout started by mistake cannot be finished (no sets) and blocks a new one (entry 41); the only way out is the admin.
- A view for editing a finished session (adding, changing and deleting sets). `log_set` already accepts finished sessions, and `Max` numbering already handles deleted sets.
- The POST views for start, set and finish, and HTMX for the set form.

## 43. Starting a workout from the "today" page: `start_session_view`

**Date:** 2026-12-01

**Decision:** the first POST view of the workout flow. `start_session_view` (`training:start_session`, `/trainings/sessions/start/`) calls `start_session(request.user)` from entry 41 and redirects to `training:today`. The view stays thin: the service decides which day to start, so the form sends only the CSRF token and there is no `planned_day` in the request that a user could change.

- **POST only (`require_POST`).** Starting a session changes state, so a GET (a typed URL, a link preview, a browser prefetch) must not create one. A logged-in GET gets 405 with `Allow: POST`.
- **`login_required` is the outer decorator.** Decorators are applied bottom-up when the function is defined, but run top-down on a request, so the outer one runs first. Authentication is checked before the method: an anonymous request is redirected to login whatever its method, and gets no information about the endpoint (no 405).
- **No profile → onboarding**, the same `has_profile` check as in `today`. The button is not shown to such a user, but a POST can be sent without the page, so the view checks it itself.
- **No `try/except`.** `start_session` catches the `IntegrityError` of a double submit internally and returns the existing session (entry 41), so nothing reaches the view.
- **`created` is ignored; always Post/Redirect/Get.** A new session and an already running one end the same way: a redirect to `today`, which shows the session in progress (entry 40). Refreshing the page after the start does not resend the form. A message such as "workout already in progress" is not needed yet, because `today` hides the start button while a session is open.
- **The view has no template and no context**, so its docstring describes its responses instead of context keys.

**The start button in `today.html`:** a `<form method="post">` with `{% csrf_token %}` in two of the three states: under the exercise list of the next planned day ("Start workout"), and in the empty state ("Start off-plan workout", entry 41). It is not shown while a session is open. The form appears twice in the template; it will be moved to an include only if a third place needs it.

**Alternatives considered:**

- `require_POST` as the outer decorator: an anonymous GET would get 405 instead of a login redirect.
- Sending `planned_day` in the form: the view would have to validate a value the service already computes.
- Different redirects for `created=True` and `False`: both cases should show the same page.

**Tests:** `training/tests/test_start_session_view.py`: a POST starts a session on day 1 of `logged_in_cycle` and redirects to `today`; a second POST keeps the same session (same `pk`, so a view that replaced the session would fail); a logged-in GET gets 405 with `Allow: POST` and creates nothing; an anonymous POST and an anonymous GET are both redirected to login (the GET test is the only one that fails if the decorators are swapped); a user without a block gets an off-plan session; `follow=True` shows "In progress" with `session` set and `day` `None` on `today`; a user without a profile is redirected to onboarding. The URL is reversed in a fixture, so before the route existed every test failed on its own with `NoReverseMatch` instead of breaking collection. Three tests in `test_today_view.py` check the button by its `action` attribute, not by its text, so a button outside the form or pointing elsewhere would fail: it is shown in the day state and the empty state and hidden in the session state. The test client skips CSRF checks, so the CSRF token was checked by hand in the browser (403 without it). Every view test was checked by breaking the code on purpose (each decorator, their order, `redirect` → `render`, the form in the session state). The tests and the view were written by the author; the template change and the view's docstring by Claude, reviewed by the author.

**Deferred:**

- The POST views for logging a set and finishing a session, and HTMX for the set form.
- `cancel_session` (entry 42).
