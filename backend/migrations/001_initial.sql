-- CampusHub schema v1; canonical runtime migration is python -m app.migrate.

BEGIN;

CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE users (
	id SERIAL NOT NULL, 
	email VARCHAR(254) NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	password_hash VARCHAR(256) NOT NULL, 
	role VARCHAR(16) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_user_role CHECK (role IN ('student','admin')), 
	UNIQUE (email)
);

CREATE TABLE audit_logs (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	source VARCHAR(24) NOT NULL, 
	action VARCHAR(64) NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	input_data JSON NOT NULL, 
	before_data JSON, 
	after_data JSON, 
	error TEXT, 
	entity_type VARCHAR(30), 
	entity_id INTEGER, 
	version INTEGER, 
	request_id VARCHAR(128), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	UNIQUE (request_id)
);

CREATE TABLE notifications (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	kind VARCHAR(40) NOT NULL, 
	message VARCHAR(500) NOT NULL, 
	payload JSON NOT NULL, 
	event_key VARCHAR(160) NOT NULL, 
	read_at TIMESTAMP WITH TIME ZONE, 
	delivered_at TIMESTAMP WITH TIME ZONE, 
	delivery_attempts INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	UNIQUE (event_key)
);

CREATE TABLE resources (
	id SERIAL NOT NULL, 
	owner_id INTEGER NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	kind VARCHAR(24) NOT NULL, 
	location VARCHAR(160) NOT NULL, 
	capacity INTEGER NOT NULL, 
	description TEXT NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	version INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_resource_kind CHECK (kind IN ('study_room','meeting_room','equipment')), 
	CONSTRAINT ck_resource_status CHECK (status IN ('active','maintenance','archived')), 
	CONSTRAINT ck_resource_capacity CHECK (capacity > 0 AND capacity <= 500), 
	CONSTRAINT ck_resource_version CHECK (version > 0), 
	FOREIGN KEY(owner_id) REFERENCES users (id)
);

CREATE TABLE bookings (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	resource_id INTEGER NOT NULL, 
	start_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	end_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	version INTEGER NOT NULL, 
	idempotency_key VARCHAR(128) NOT NULL, 
	reminder_sent BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_booking_idempotency UNIQUE (user_id, idempotency_key), 
	CONSTRAINT ck_booking_interval CHECK (end_at > start_at), 
	CONSTRAINT ck_booking_status CHECK (status IN ('confirmed','cancelled','completed')), 
	CONSTRAINT ck_booking_version CHECK (version > 0), 
	CONSTRAINT ex_booking_overlap EXCLUDE USING gist (resource_id WITH =, tstzrange(start_at, end_at, '[)') WITH &&) WHERE (status = 'confirmed'), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(resource_id) REFERENCES resources (id)
);

CREATE TABLE daily_stats (
	id SERIAL NOT NULL, 
	resource_id INTEGER NOT NULL, 
	day DATE NOT NULL, 
	bookings_count INTEGER NOT NULL, 
	cancelled_count INTEGER NOT NULL, 
	booked_minutes FLOAT NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_daily_resource_day UNIQUE (resource_id, day), 
	CONSTRAINT ck_stats_nonnegative CHECK (booked_minutes >= 0 AND bookings_count >= 0 AND cancelled_count >= 0), 
	FOREIGN KEY(resource_id) REFERENCES resources (id)
);

CREATE TABLE waitlist (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	resource_id INTEGER NOT NULL, 
	start_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	end_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	booking_id INTEGER, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_waitlist_interval CHECK (end_at > start_at), 
	CONSTRAINT ck_waitlist_status CHECK (status IN ('waiting','promoted','withdrawn','expired')), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(resource_id) REFERENCES resources (id), 
	FOREIGN KEY(booking_id) REFERENCES bookings (id)
);

CREATE INDEX ix_audit_user_created ON audit_logs (user_id, created_at);

CREATE INDEX ix_notification_pending ON notifications (delivered_at, id);

CREATE INDEX ix_notification_user_created ON notifications (user_id, created_at);

CREATE INDEX ix_resource_search ON resources (status, kind, id);

CREATE INDEX ix_booking_resource_time ON bookings (resource_id, start_at);

CREATE INDEX ix_booking_status_end ON bookings (status, end_at);

CREATE INDEX ix_booking_user_time ON bookings (user_id, start_at);

CREATE INDEX ix_daily_day ON daily_stats (day);

CREATE INDEX ix_waitlist_fifo ON waitlist (resource_id, status, created_at, id);

CREATE UNIQUE INDEX uq_waitlist_active ON waitlist (user_id, resource_id, start_at, end_at) WHERE status = 'waiting';

CREATE INDEX ix_resource_text_trgm ON resources USING gin ((name || ' ' || location || ' ' || description) gin_trgm_ops);

COMMIT;
