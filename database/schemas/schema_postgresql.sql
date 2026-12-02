BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE TABLE error_logs (
    source VARCHAR(50) NOT NULL, 
    level VARCHAR(20) NOT NULL, 
    message TEXT NOT NULL, 
    traceback TEXT, 
    context JSONB NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id)
);

CREATE INDEX ix_error_logs_created_at ON error_logs (created_at);

CREATE INDEX ix_error_logs_source ON error_logs (source);

CREATE TABLE model_registry (
    name VARCHAR(120) NOT NULL, 
    task VARCHAR(50) NOT NULL, 
    source VARCHAR(300) NOT NULL, 
    revision VARCHAR(100), 
    version VARCHAR(50) NOT NULL, 
    architecture VARCHAR(80) NOT NULL, 
    supported_tasks JSONB NOT NULL, 
    hardware JSONB NOT NULL, 
    checksum_sha256 VARCHAR(64), 
    install_config JSONB NOT NULL, 
    license VARCHAR(100) NOT NULL, 
    license_url VARCHAR(300), 
    commercial_use VARCHAR(20) NOT NULL, 
    license_reviewed_by VARCHAR(200), 
    license_reviewed_at TIMESTAMP WITH TIME ZONE, 
    is_active BOOLEAN NOT NULL, 
    config JSONB NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_aimodel_task_name UNIQUE (task, name)
);

CREATE INDEX ix_model_registry_created_at ON model_registry (created_at);

CREATE INDEX ix_model_registry_is_active ON model_registry (is_active);

CREATE INDEX ix_model_registry_task ON model_registry (task);

CREATE TABLE organizations (
    name VARCHAR(200) NOT NULL, 
    slug VARCHAR(100) NOT NULL, 
    is_personal BOOLEAN NOT NULL, 
    plan VARCHAR(30) NOT NULL, 
    is_suspended BOOLEAN NOT NULL, 
    credit_balance INTEGER NOT NULL, 
    policies JSONB NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id)
);

CREATE INDEX ix_organizations_created_at ON organizations (created_at);

CREATE UNIQUE INDEX ix_organizations_slug ON organizations (slug);

CREATE TABLE permissions (
    code VARCHAR(100) NOT NULL, 
    description VARCHAR(255) NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id)
);

CREATE UNIQUE INDEX ix_permissions_code ON permissions (code);

CREATE INDEX ix_permissions_created_at ON permissions (created_at);

CREATE TABLE roles (
    name VARCHAR(50) NOT NULL, 
    description VARCHAR(255) NOT NULL, 
    daily_generation_quota INTEGER, 
    storage_quota_mb INTEGER, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id)
);

CREATE INDEX ix_roles_created_at ON roles (created_at);

CREATE UNIQUE INDEX ix_roles_name ON roles (name);

CREATE TABLE system_config (
    key VARCHAR(100) NOT NULL, 
    value JSONB, 
    description VARCHAR(300) NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (key)
);

CREATE INDEX ix_system_config_created_at ON system_config (created_at);

CREATE TABLE users (
    email VARCHAR(255) NOT NULL, 
    password_hash VARCHAR(255) NOT NULL, 
    full_name VARCHAR(200) NOT NULL, 
    is_active BOOLEAN NOT NULL, 
    is_suspended BOOLEAN NOT NULL, 
    suspension_reason VARCHAR(500), 
    last_login_at TIMESTAMP WITH TIME ZONE, 
    failed_login_attempts INTEGER NOT NULL, 
    locked_until TIMESTAMP WITH TIME ZONE, 
    mfa_enabled BOOLEAN NOT NULL, 
    mfa_secret VARCHAR(512), 
    is_platform_admin BOOLEAN NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id)
);

CREATE INDEX ix_users_created_at ON users (created_at);

CREATE UNIQUE INDEX ix_users_email ON users (email);

CREATE TABLE api_keys (
    user_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    prefix VARCHAR(16) NOT NULL, 
    key_hash VARCHAR(64) NOT NULL, 
    scopes JSONB NOT NULL, 
    last_used_at TIMESTAMP WITH TIME ZONE, 
    expires_at TIMESTAMP WITH TIME ZONE, 
    revoked BOOLEAN NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (key_hash)
);

CREATE INDEX ix_api_keys_created_at ON api_keys (created_at);

CREATE INDEX ix_api_keys_org_id ON api_keys (org_id);

CREATE INDEX ix_api_keys_prefix ON api_keys (prefix);

CREATE INDEX ix_api_keys_user_id ON api_keys (user_id);

CREATE TABLE audit_logs (
    actor_id UUID, 
    action VARCHAR(100) NOT NULL, 
    target_type VARCHAR(50), 
    target_id VARCHAR(64), 
    ip_address VARCHAR(64), 
    details JSONB NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_audit_logs_action ON audit_logs (action);

CREATE INDEX ix_audit_logs_actor_id ON audit_logs (actor_id);

CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at);

CREATE TABLE backup_records (
    kind VARCHAR(20) NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    location VARCHAR(500), 
    size_bytes BIGINT, 
    requested_by_id UUID, 
    notes TEXT NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(requested_by_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_backup_records_created_at ON backup_records (created_at);

CREATE TABLE billing_transactions (
    org_id UUID NOT NULL, 
    user_id UUID, 
    kind VARCHAR(30) NOT NULL, 
    description VARCHAR(300) NOT NULL, 
    amount_cents INTEGER NOT NULL, 
    currency VARCHAR(3) NOT NULL, 
    credits INTEGER NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    provider_ref VARCHAR(200), 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_billing_transactions_created_at ON billing_transactions (created_at);

CREATE INDEX ix_billing_transactions_org_id ON billing_transactions (org_id);

CREATE TABLE brands (
    org_id UUID NOT NULL, 
    owner_id UUID NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    description TEXT NOT NULL, 
    guidelines JSONB NOT NULL, 
    logo_key VARCHAR(500), 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_brands_created_at ON brands (created_at);

CREATE INDEX ix_brands_org_id ON brands (org_id);

CREATE TABLE consent_records (
    subject_name VARCHAR(1024) NOT NULL, 
    subject_contact VARCHAR(1024), 
    subject_is_adult BOOLEAN NOT NULL, 
    scope TEXT NOT NULL, 
    document_key VARCHAR(500), 
    expires_at TIMESTAMP WITH TIME ZONE, 
    verified BOOLEAN NOT NULL, 
    verified_by_id UUID, 
    revoked BOOLEAN NOT NULL, 
    owner_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(verified_by_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_consent_records_created_at ON consent_records (created_at);

CREATE INDEX ix_consent_records_org_id ON consent_records (org_id);

CREATE INDEX ix_consent_records_owner_id ON consent_records (owner_id);

CREATE TABLE devices (
    user_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    platform VARCHAR(30) NOT NULL, 
    app_version VARCHAR(30) NOT NULL, 
    secret_hash VARCHAR(255) NOT NULL, 
    gpus JSONB NOT NULL, 
    agent_enabled BOOLEAN NOT NULL, 
    last_seen_at TIMESTAMP WITH TIME ZONE, 
    revoked BOOLEAN NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_devices_created_at ON devices (created_at);

CREATE INDEX ix_devices_org_id ON devices (org_id);

CREATE INDEX ix_devices_user_id ON devices (user_id);

CREATE TABLE model_categories (
    owner_id UUID, 
    org_id UUID, 
    slug VARCHAR(80) NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    description TEXT NOT NULL, 
    is_builtin BOOLEAN NOT NULL, 
    prompt_template TEXT NOT NULL, 
    negative_prompt TEXT NOT NULL, 
    default_attributes JSONB NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_category_org_slug UNIQUE (org_id, slug)
);

CREATE INDEX ix_model_categories_created_at ON model_categories (created_at);

CREATE INDEX ix_model_categories_org_id ON model_categories (org_id);

CREATE INDEX ix_model_categories_owner_id ON model_categories (owner_id);

CREATE INDEX ix_model_categories_slug ON model_categories (slug);

CREATE TABLE model_licenses (
    registry_id UUID NOT NULL, 
    license_name VARCHAR(150) NOT NULL, 
    license_url VARCHAR(300), 
    commercial_use VARCHAR(20) NOT NULL, 
    restrictions TEXT NOT NULL, 
    reviewed_by VARCHAR(200) NOT NULL, 
    reviewed_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    evidence TEXT NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(registry_id) REFERENCES model_registry (id) ON DELETE CASCADE
);

CREATE INDEX ix_model_licenses_created_at ON model_licenses (created_at);

CREATE INDEX ix_model_licenses_registry_id ON model_licenses (registry_id);

CREATE TABLE notifications (
    user_id UUID NOT NULL, 
    kind VARCHAR(40) NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    body TEXT NOT NULL, 
    link VARCHAR(300), 
    read_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_notifications_created_at ON notifications (created_at);

CREATE INDEX ix_notifications_read_at ON notifications (read_at);

CREATE INDEX ix_notifications_user_id ON notifications (user_id);

CREATE TABLE organization_members (
    org_id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    role VARCHAR(20) NOT NULL, 
    team VARCHAR(100), 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_org_member UNIQUE (org_id, user_id)
);

CREATE INDEX ix_organization_members_created_at ON organization_members (created_at);

CREATE INDEX ix_organization_members_org_id ON organization_members (org_id);

CREATE INDEX ix_organization_members_user_id ON organization_members (user_id);

CREATE TABLE outfits (
    name VARCHAR(200) NOT NULL, 
    description TEXT NOT NULL, 
    product_ids JSONB NOT NULL, 
    style_tags JSONB NOT NULL, 
    owner_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_outfits_created_at ON outfits (created_at);

CREATE INDEX ix_outfits_org_id ON outfits (org_id);

CREATE INDEX ix_outfits_owner_id ON outfits (owner_id);

CREATE TABLE projects (
    name VARCHAR(200) NOT NULL, 
    description TEXT NOT NULL, 
    archived BOOLEAN NOT NULL, 
    saved_settings JSONB NOT NULL, 
    tags JSONB NOT NULL, 
    revision INTEGER NOT NULL, 
    revision_log JSONB NOT NULL, 
    owner_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_projects_archived ON projects (archived);

CREATE INDEX ix_projects_created_at ON projects (created_at);

CREATE INDEX ix_projects_org_id ON projects (org_id);

CREATE INDEX ix_projects_owner_id ON projects (owner_id);

CREATE TABLE role_permissions (
    role_id UUID NOT NULL, 
    permission_id UUID NOT NULL, 
    PRIMARY KEY (role_id, permission_id), 
    FOREIGN KEY(permission_id) REFERENCES permissions (id) ON DELETE CASCADE, 
    FOREIGN KEY(role_id) REFERENCES roles (id) ON DELETE CASCADE
);

CREATE TABLE storage_records (
    user_id UUID NOT NULL, 
    org_id UUID, 
    storage_key VARCHAR(500) NOT NULL, 
    size_bytes BIGINT NOT NULL, 
    content_type VARCHAR(100) NOT NULL, 
    purpose VARCHAR(40) NOT NULL, 
    sha256 VARCHAR(64), 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (storage_key)
);

CREATE INDEX ix_storage_records_created_at ON storage_records (created_at);

CREATE INDEX ix_storage_records_org_id ON storage_records (org_id);

CREATE INDEX ix_storage_records_sha256 ON storage_records (sha256);

CREATE INDEX ix_storage_records_user_id ON storage_records (user_id);

CREATE TABLE subscriptions (
    user_id UUID, 
    org_id UUID, 
    plan VARCHAR(50) NOT NULL, 
    billing_cycle VARCHAR(10) NOT NULL, 
    monthly_credits INTEGER NOT NULL, 
    seats INTEGER NOT NULL, 
    features JSONB NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    daily_generation_quota INTEGER, 
    storage_quota_mb INTEGER, 
    commercial_use BOOLEAN NOT NULL, 
    current_period_start TIMESTAMP WITH TIME ZONE, 
    current_period_end TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_subscriptions_created_at ON subscriptions (created_at);

CREATE INDEX ix_subscriptions_org_id ON subscriptions (org_id);

CREATE INDEX ix_subscriptions_user_id ON subscriptions (user_id);

CREATE TABLE usage_quotas (
    org_id UUID NOT NULL, 
    user_id UUID, 
    metric VARCHAR(40) NOT NULL, 
    limit_value BIGINT NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_quota UNIQUE (org_id, user_id, metric)
);

CREATE INDEX ix_usage_quotas_created_at ON usage_quotas (created_at);

CREATE INDEX ix_usage_quotas_org_id ON usage_quotas (org_id);

CREATE INDEX ix_usage_quotas_user_id ON usage_quotas (user_id);

CREATE TABLE user_roles (
    user_id UUID NOT NULL, 
    role_id UUID NOT NULL, 
    PRIMARY KEY (user_id, role_id), 
    FOREIGN KEY(role_id) REFERENCES roles (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE user_settings (
    user_id UUID NOT NULL, 
    theme VARCHAR(10) NOT NULL, 
    default_candidates INTEGER NOT NULL, 
    default_resolution VARCHAR(20) NOT NULL, 
    advanced_mode BOOLEAN NOT NULL, 
    preferences JSONB NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    UNIQUE (user_id)
);

CREATE INDEX ix_user_settings_created_at ON user_settings (created_at);

CREATE TABLE asset_folders (
    project_id UUID NOT NULL, 
    parent_id UUID, 
    name VARCHAR(200) NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(parent_id) REFERENCES asset_folders (id) ON DELETE CASCADE, 
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE
);

CREATE INDEX ix_asset_folders_created_at ON asset_folders (created_at);

CREATE INDEX ix_asset_folders_project_id ON asset_folders (project_id);

CREATE TABLE gpu_workers (
    worker_id VARCHAR(100) NOT NULL, 
    hostname VARCHAR(200) NOT NULL, 
    location VARCHAR(20) NOT NULL, 
    pools JSONB NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    status_detail VARCHAR(500) NOT NULL, 
    org_id UUID, 
    device_id UUID, 
    loaded_models JSONB NOT NULL, 
    jobs_completed INTEGER NOT NULL, 
    jobs_failed INTEGER NOT NULL, 
    engine VARCHAR(30) NOT NULL, 
    capabilities JSONB NOT NULL, 
    gpus JSONB NOT NULL, 
    last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    current_job_id UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(device_id) REFERENCES devices (id) ON DELETE CASCADE, 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    UNIQUE (worker_id)
);

CREATE INDEX ix_gpu_workers_created_at ON gpu_workers (created_at);

CREATE INDEX ix_gpu_workers_org_id ON gpu_workers (org_id);

CREATE TABLE model_profiles (
    project_id UUID, 
    category_id UUID, 
    model_code VARCHAR(20) NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    gender VARCHAR(6) NOT NULL, 
    status VARCHAR(8) NOT NULL, 
    attributes JSONB NOT NULL, 
    base_prompt TEXT NOT NULL, 
    negative_prompt TEXT NOT NULL, 
    seed BIGINT, 
    identity_strength FLOAT NOT NULL, 
    lora_path VARCHAR(500), 
    lora_trigger VARCHAR(50), 
    lora_scale FLOAT NOT NULL, 
    current_version INTEGER NOT NULL, 
    is_private BOOLEAN NOT NULL, 
    cover_image_id UUID, 
    duplicated_from_id UUID, 
    tags JSONB NOT NULL, 
    is_favorite BOOLEAN NOT NULL, 
    brand_id UUID, 
    identity_report JSONB NOT NULL, 
    owner_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(brand_id) REFERENCES brands (id) ON DELETE SET NULL, 
    FOREIGN KEY(category_id) REFERENCES model_categories (id) ON DELETE SET NULL, 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL
);

CREATE INDEX ix_model_profiles_brand_id ON model_profiles (brand_id);

CREATE INDEX ix_model_profiles_created_at ON model_profiles (created_at);

CREATE UNIQUE INDEX ix_model_profiles_model_code ON model_profiles (model_code);

CREATE INDEX ix_model_profiles_org_id ON model_profiles (org_id);

CREATE INDEX ix_model_profiles_owner_id ON model_profiles (owner_id);

CREATE INDEX ix_model_profiles_project_id ON model_profiles (project_id);

CREATE INDEX ix_model_profiles_status ON model_profiles (status);

CREATE TABLE products (
    project_id UUID, 
    name VARCHAR(200) NOT NULL, 
    sku VARCHAR(100), 
    category VARCHAR(50) NOT NULL, 
    image_key VARCHAR(500) NOT NULL, 
    cutout_key VARCHAR(500), 
    extra_view_keys JSONB NOT NULL, 
    color_profile JSONB NOT NULL, 
    description TEXT NOT NULL, 
    tags JSONB NOT NULL, 
    owner_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL
);

CREATE INDEX ix_products_created_at ON products (created_at);

CREATE INDEX ix_products_org_id ON products (org_id);

CREATE INDEX ix_products_owner_id ON products (owner_id);

CREATE INDEX ix_products_project_id ON products (project_id);

CREATE INDEX ix_products_sku ON products (sku);

CREATE TABLE user_sessions (
    user_id UUID NOT NULL, 
    refresh_jti VARCHAR(64) NOT NULL, 
    user_agent VARCHAR(300) NOT NULL, 
    ip_address VARCHAR(64), 
    device_id UUID, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    revoked_at TIMESTAMP WITH TIME ZONE, 
    last_used_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(device_id) REFERENCES devices (id) ON DELETE SET NULL, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_user_sessions_created_at ON user_sessions (created_at);

CREATE UNIQUE INDEX ix_user_sessions_refresh_jti ON user_sessions (refresh_jti);

CREATE INDEX ix_user_sessions_user_id ON user_sessions (user_id);

CREATE TABLE garment_assets (
    product_id UUID NOT NULL, 
    view VARCHAR(20) NOT NULL, 
    kind VARCHAR(20) NOT NULL, 
    storage_key VARCHAR(500) NOT NULL, 
    color_profile JSONB NOT NULL, 
    placement JSONB NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE CASCADE
);

CREATE INDEX ix_garment_assets_created_at ON garment_assets (created_at);

CREATE INDEX ix_garment_assets_product_id ON garment_assets (product_id);

CREATE TABLE influencer_profiles (
    model_id UUID, 
    kind VARCHAR(20) NOT NULL, 
    brand_id UUID, 
    name VARCHAR(120) NOT NULL, 
    handle VARCHAR(60), 
    bio TEXT NOT NULL, 
    personality JSONB NOT NULL, 
    brand_positioning TEXT NOT NULL, 
    visual_style JSONB NOT NULL, 
    content_themes JSONB NOT NULL, 
    hashtags JSONB NOT NULL, 
    disclosure_text VARCHAR(200) NOT NULL, 
    owner_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(brand_id) REFERENCES brands (id) ON DELETE SET NULL, 
    FOREIGN KEY(model_id) REFERENCES model_profiles (id) ON DELETE SET NULL, 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_influencer_profiles_brand_id ON influencer_profiles (brand_id);

CREATE INDEX ix_influencer_profiles_created_at ON influencer_profiles (created_at);

CREATE INDEX ix_influencer_profiles_kind ON influencer_profiles (kind);

CREATE INDEX ix_influencer_profiles_model_id ON influencer_profiles (model_id);

CREATE INDEX ix_influencer_profiles_org_id ON influencer_profiles (org_id);

CREATE INDEX ix_influencer_profiles_owner_id ON influencer_profiles (owner_id);

CREATE TABLE model_versions (
    model_id UUID NOT NULL, 
    version INTEGER NOT NULL, 
    snapshot JSONB NOT NULL, 
    note VARCHAR(500) NOT NULL, 
    created_by_id UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL, 
    FOREIGN KEY(model_id) REFERENCES model_profiles (id) ON DELETE CASCADE, 
    CONSTRAINT uq_model_version UNIQUE (model_id, version)
);

CREATE INDEX ix_model_versions_created_at ON model_versions (created_at);

CREATE INDEX ix_model_versions_model_id ON model_versions (model_id);

CREATE TABLE worker_heartbeats (
    worker_id UUID NOT NULL, 
    gpus JSONB NOT NULL, 
    current_job_id UUID, 
    status VARCHAR(20) NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(worker_id) REFERENCES gpu_workers (id) ON DELETE CASCADE
);

CREATE INDEX ix_worker_heartbeats_created_at ON worker_heartbeats (created_at);

CREATE INDEX ix_worker_heartbeats_worker_id ON worker_heartbeats (worker_id);

CREATE TABLE campaigns (
    influencer_id UUID, 
    project_id UUID, 
    brand_id UUID, 
    name VARCHAR(200) NOT NULL, 
    brand VARCHAR(200) NOT NULL, 
    objective TEXT NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    start_date DATE, 
    end_date DATE, 
    image_ids JSONB NOT NULL, 
    notes TEXT NOT NULL, 
    owner_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(brand_id) REFERENCES brands (id) ON DELETE SET NULL, 
    FOREIGN KEY(influencer_id) REFERENCES influencer_profiles (id) ON DELETE SET NULL, 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL
);

CREATE INDEX ix_campaigns_brand_id ON campaigns (brand_id);

CREATE INDEX ix_campaigns_created_at ON campaigns (created_at);

CREATE INDEX ix_campaigns_influencer_id ON campaigns (influencer_id);

CREATE INDEX ix_campaigns_org_id ON campaigns (org_id);

CREATE INDEX ix_campaigns_owner_id ON campaigns (owner_id);

CREATE INDEX ix_campaigns_status ON campaigns (status);

CREATE TABLE content_calendar (
    influencer_id UUID NOT NULL, 
    campaign_id UUID, 
    scheduled_for TIMESTAMP WITH TIME ZONE NOT NULL, 
    platform VARCHAR(30) NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    caption TEXT NOT NULL, 
    hashtags JSONB NOT NULL, 
    image_ids JSONB NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    owner_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(campaign_id) REFERENCES campaigns (id) ON DELETE SET NULL, 
    FOREIGN KEY(influencer_id) REFERENCES influencer_profiles (id) ON DELETE CASCADE, 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_content_calendar_campaign_id ON content_calendar (campaign_id);

CREATE INDEX ix_content_calendar_created_at ON content_calendar (created_at);

CREATE INDEX ix_content_calendar_influencer_id ON content_calendar (influencer_id);

CREATE INDEX ix_content_calendar_org_id ON content_calendar (org_id);

CREATE INDEX ix_content_calendar_owner_id ON content_calendar (owner_id);

CREATE INDEX ix_content_calendar_scheduled_for ON content_calendar (scheduled_for);

CREATE TABLE photoshoots (
    project_id UUID, 
    model_id UUID, 
    outfit_id UUID, 
    campaign_id UUID, 
    name VARCHAR(200) NOT NULL, 
    scene VARCHAR(50) NOT NULL, 
    settings JSONB NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    owner_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(campaign_id) REFERENCES campaigns (id) ON DELETE SET NULL, 
    FOREIGN KEY(model_id) REFERENCES model_profiles (id) ON DELETE SET NULL, 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(outfit_id) REFERENCES outfits (id) ON DELETE SET NULL, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL
);

CREATE INDEX ix_photoshoots_campaign_id ON photoshoots (campaign_id);

CREATE INDEX ix_photoshoots_created_at ON photoshoots (created_at);

CREATE INDEX ix_photoshoots_model_id ON photoshoots (model_id);

CREATE INDEX ix_photoshoots_org_id ON photoshoots (org_id);

CREATE INDEX ix_photoshoots_owner_id ON photoshoots (owner_id);

CREATE INDEX ix_photoshoots_project_id ON photoshoots (project_id);

CREATE TABLE generation_jobs (
    project_id UUID, 
    model_id UUID, 
    photoshoot_id UUID, 
    job_type VARCHAR(18) NOT NULL, 
    status VARCHAR(9) NOT NULL, 
    priority INTEGER NOT NULL, 
    pool VARCHAR(20) NOT NULL, 
    execution_mode VARCHAR(20) NOT NULL, 
    target_device_id UUID, 
    quality_mode VARCHAR(20) NOT NULL, 
    cancel_requested BOOLEAN NOT NULL, 
    progress FLOAT NOT NULL, 
    message VARCHAR(500) NOT NULL, 
    error TEXT, 
    worker_id VARCHAR(100), 
    attempts INTEGER NOT NULL, 
    started_at TIMESTAMP WITH TIME ZONE, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    heartbeat_at TIMESTAMP WITH TIME ZONE, 
    result JSONB NOT NULL, 
    owner_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(model_id) REFERENCES model_profiles (id) ON DELETE SET NULL, 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(photoshoot_id) REFERENCES photoshoots (id) ON DELETE SET NULL, 
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL, 
    FOREIGN KEY(target_device_id) REFERENCES devices (id) ON DELETE SET NULL
);

CREATE INDEX ix_generation_jobs_created_at ON generation_jobs (created_at);

CREATE INDEX ix_generation_jobs_job_type ON generation_jobs (job_type);

CREATE INDEX ix_generation_jobs_model_id ON generation_jobs (model_id);

CREATE INDEX ix_generation_jobs_org_id ON generation_jobs (org_id);

CREATE INDEX ix_generation_jobs_owner_id ON generation_jobs (owner_id);

CREATE INDEX ix_generation_jobs_photoshoot_id ON generation_jobs (photoshoot_id);

CREATE INDEX ix_generation_jobs_pool ON generation_jobs (pool);

CREATE INDEX ix_generation_jobs_project_id ON generation_jobs (project_id);

CREATE INDEX ix_generation_jobs_status ON generation_jobs (status);

CREATE INDEX ix_jobs_queue ON generation_jobs (status, priority, created_at);

CREATE TABLE generated_assets (
    job_id UUID, 
    model_id UUID, 
    project_id UUID, 
    parent_image_id UUID, 
    storage_key VARCHAR(500) NOT NULL, 
    thumbnail_key VARCHAR(500), 
    width INTEGER NOT NULL, 
    height INTEGER NOT NULL, 
    size_bytes BIGINT NOT NULL, 
    seed BIGINT, 
    kind VARCHAR(30) NOT NULL, 
    is_favorite BOOLEAN NOT NULL, 
    is_deleted BOOLEAN NOT NULL, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    review_status VARCHAR(20) NOT NULL, 
    ai_generated BOOLEAN NOT NULL, 
    quality JSONB NOT NULL, 
    tags JSONB NOT NULL, 
    meta JSONB NOT NULL, 
    owner_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(job_id) REFERENCES generation_jobs (id) ON DELETE SET NULL, 
    FOREIGN KEY(model_id) REFERENCES model_profiles (id) ON DELETE SET NULL, 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(parent_image_id) REFERENCES generated_assets (id) ON DELETE SET NULL, 
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL
);

CREATE INDEX ix_generated_assets_created_at ON generated_assets (created_at);

CREATE INDEX ix_generated_assets_is_deleted ON generated_assets (is_deleted);

CREATE INDEX ix_generated_assets_is_favorite ON generated_assets (is_favorite);

CREATE INDEX ix_generated_assets_job_id ON generated_assets (job_id);

CREATE INDEX ix_generated_assets_model_id ON generated_assets (model_id);

CREATE INDEX ix_generated_assets_org_id ON generated_assets (org_id);

CREATE INDEX ix_generated_assets_owner_id ON generated_assets (owner_id);

CREATE INDEX ix_generated_assets_project_id ON generated_assets (project_id);

CREATE TABLE generation_parameters (
    job_id UUID NOT NULL, 
    prompt TEXT NOT NULL, 
    negative_prompt TEXT NOT NULL, 
    user_prompt TEXT NOT NULL, 
    width INTEGER NOT NULL, 
    height INTEGER NOT NULL, 
    steps INTEGER NOT NULL, 
    guidance_scale FLOAT NOT NULL, 
    seed BIGINT, 
    num_images INTEGER NOT NULL, 
    strength FLOAT, 
    sampler VARCHAR(50) NOT NULL, 
    base_model VARCHAR(100), 
    attributes JSONB NOT NULL, 
    inputs JSONB NOT NULL, 
    extra JSONB NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(job_id) REFERENCES generation_jobs (id) ON DELETE CASCADE, 
    UNIQUE (job_id)
);

CREATE INDEX ix_generation_parameters_created_at ON generation_parameters (created_at);

CREATE TABLE identity_training_jobs (
    model_id UUID NOT NULL, 
    generation_job_id UUID, 
    status VARCHAR(9) NOT NULL, 
    steps INTEGER NOT NULL, 
    rank INTEGER NOT NULL, 
    learning_rate FLOAT NOT NULL, 
    trigger_word VARCHAR(50) NOT NULL, 
    output_path VARCHAR(500), 
    metrics JSONB NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(generation_job_id) REFERENCES generation_jobs (id) ON DELETE SET NULL, 
    FOREIGN KEY(model_id) REFERENCES model_profiles (id) ON DELETE CASCADE
);

CREATE INDEX ix_identity_training_jobs_created_at ON identity_training_jobs (created_at);

CREATE INDEX ix_identity_training_jobs_model_id ON identity_training_jobs (model_id);

CREATE TABLE moderation_events (
    user_id UUID, 
    job_id UUID, 
    stage VARCHAR(20) NOT NULL, 
    verdict VARCHAR(20) NOT NULL, 
    reasons JSONB NOT NULL, 
    excerpt TEXT NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(job_id) REFERENCES generation_jobs (id) ON DELETE SET NULL, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_moderation_events_created_at ON moderation_events (created_at);

CREATE INDEX ix_moderation_events_user_id ON moderation_events (user_id);

CREATE TABLE usage_records (
    user_id UUID NOT NULL, 
    org_id UUID, 
    job_id UUID, 
    kind VARCHAR(40) NOT NULL, 
    credits INTEGER NOT NULL, 
    units INTEGER NOT NULL, 
    gpu_seconds FLOAT NOT NULL, 
    day DATE NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(job_id) REFERENCES generation_jobs (id) ON DELETE SET NULL, 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_usage_records_created_at ON usage_records (created_at);

CREATE INDEX ix_usage_records_day ON usage_records (day);

CREATE INDEX ix_usage_records_kind ON usage_records (kind);

CREATE INDEX ix_usage_records_org_id ON usage_records (org_id);

CREATE INDEX ix_usage_records_user_id ON usage_records (user_id);

CREATE INDEX ix_usage_user_day ON usage_records (user_id, day);

CREATE TABLE asset_tags (
    org_id UUID NOT NULL, 
    asset_id UUID NOT NULL, 
    tag VARCHAR(60) NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(asset_id) REFERENCES generated_assets (id) ON DELETE CASCADE, 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    CONSTRAINT uq_asset_tag UNIQUE (asset_id, tag)
);

CREATE INDEX ix_asset_tags_asset_id ON asset_tags (asset_id);

CREATE INDEX ix_asset_tags_created_at ON asset_tags (created_at);

CREATE INDEX ix_asset_tags_org_id ON asset_tags (org_id);

CREATE INDEX ix_asset_tags_tag ON asset_tags (tag);

CREATE TABLE content_reports (
    reporter_id UUID, 
    asset_id UUID, 
    model_id UUID, 
    reason VARCHAR(40) NOT NULL, 
    details TEXT NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    resolution TEXT NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(asset_id) REFERENCES generated_assets (id) ON DELETE SET NULL, 
    FOREIGN KEY(model_id) REFERENCES model_profiles (id) ON DELETE SET NULL, 
    FOREIGN KEY(reporter_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_content_reports_created_at ON content_reports (created_at);

CREATE INDEX ix_content_reports_status ON content_reports (status);

CREATE TABLE image_edits (
    source_image_id UUID, 
    source_upload_key VARCHAR(500), 
    result_image_id UUID, 
    job_id UUID, 
    operation VARCHAR(40) NOT NULL, 
    mask_key VARCHAR(500), 
    params JSONB NOT NULL, 
    owner_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(job_id) REFERENCES generation_jobs (id) ON DELETE SET NULL, 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(result_image_id) REFERENCES generated_assets (id) ON DELETE SET NULL, 
    FOREIGN KEY(source_image_id) REFERENCES generated_assets (id) ON DELETE SET NULL
);

CREATE INDEX ix_image_edits_created_at ON image_edits (created_at);

CREATE INDEX ix_image_edits_org_id ON image_edits (org_id);

CREATE INDEX ix_image_edits_owner_id ON image_edits (owner_id);

CREATE INDEX ix_image_edits_source_image_id ON image_edits (source_image_id);

CREATE TABLE image_variations (
    source_image_id UUID NOT NULL, 
    variation_image_id UUID NOT NULL, 
    variation_type VARCHAR(40) NOT NULL, 
    params JSONB NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(source_image_id) REFERENCES generated_assets (id) ON DELETE CASCADE, 
    FOREIGN KEY(variation_image_id) REFERENCES generated_assets (id) ON DELETE CASCADE
);

CREATE INDEX ix_image_variations_created_at ON image_variations (created_at);

CREATE INDEX ix_image_variations_source_image_id ON image_variations (source_image_id);

CREATE INDEX ix_image_variations_variation_image_id ON image_variations (variation_image_id);

CREATE TABLE model_references (
    model_id UUID NOT NULL, 
    storage_key VARCHAR(500) NOT NULL, 
    source VARCHAR(20) NOT NULL, 
    source_image_id UUID, 
    view VARCHAR(30) NOT NULL, 
    expression VARCHAR(30) NOT NULL, 
    is_primary BOOLEAN NOT NULL, 
    approved BOOLEAN NOT NULL, 
    real_person BOOLEAN NOT NULL, 
    consent_id UUID, 
    face_embedding JSONB, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(consent_id) REFERENCES consent_records (id) ON DELETE RESTRICT, 
    FOREIGN KEY(model_id) REFERENCES model_profiles (id) ON DELETE CASCADE, 
    FOREIGN KEY(source_image_id) REFERENCES generated_assets (id) ON DELETE SET NULL
);

CREATE INDEX ix_model_references_created_at ON model_references (created_at);

CREATE INDEX ix_model_references_model_id ON model_references (model_id);

CREATE TABLE project_assets (
    project_id UUID NOT NULL, 
    folder_id UUID, 
    image_id UUID, 
    upload_key VARCHAR(500), 
    kind VARCHAR(30) NOT NULL, 
    tags JSONB NOT NULL, 
    note TEXT NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(folder_id) REFERENCES asset_folders (id) ON DELETE SET NULL, 
    FOREIGN KEY(image_id) REFERENCES generated_assets (id) ON DELETE CASCADE, 
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE
);

CREATE INDEX ix_project_assets_created_at ON project_assets (created_at);

CREATE INDEX ix_project_assets_folder_id ON project_assets (folder_id);

CREATE INDEX ix_project_assets_image_id ON project_assets (image_id);

CREATE INDEX ix_project_assets_project_id ON project_assets (project_id);

CREATE TABLE video_jobs (
    generation_job_id UUID, 
    source_image_id UUID, 
    mode VARCHAR(30) NOT NULL, 
    preset VARCHAR(50), 
    resolution VARCHAR(20) NOT NULL, 
    duration_seconds FLOAT NOT NULL, 
    fps INTEGER NOT NULL, 
    script_text TEXT, 
    audio_key VARCHAR(500), 
    output_key VARCHAR(500), 
    preview_key VARCHAR(500), 
    status VARCHAR(9) NOT NULL, 
    owner_id UUID NOT NULL, 
    org_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(generation_job_id) REFERENCES generation_jobs (id) ON DELETE SET NULL, 
    FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE CASCADE, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(source_image_id) REFERENCES generated_assets (id) ON DELETE SET NULL
);

CREATE INDEX ix_video_jobs_created_at ON video_jobs (created_at);

CREATE INDEX ix_video_jobs_org_id ON video_jobs (org_id);

CREATE INDEX ix_video_jobs_owner_id ON video_jobs (owner_id);

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

-- Running upgrade 0001 -> 0002

DELETE FROM video_jobs;

UPDATE generated_assets SET parent_image_id = NULL WHERE parent_image_id IN (SELECT id FROM generated_assets WHERE kind = 'video');

DELETE FROM generated_assets WHERE kind = 'video';

DELETE FROM generation_parameters WHERE job_id IN (SELECT id FROM generation_jobs WHERE job_type = 'video');

DELETE FROM generation_jobs WHERE job_type = 'video';

DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code = 'video:use');

DELETE FROM permissions WHERE code = 'video:use';

DELETE FROM system_config WHERE key = 'video.max_duration_seconds';

DELETE FROM model_registry WHERE task = 'video';

DELETE FROM usage_quotas WHERE metric = 'monthly_video_seconds';

DROP INDEX ix_video_jobs_created_at;

DROP INDEX ix_video_jobs_org_id;

DROP INDEX ix_video_jobs_owner_id;

DROP TABLE video_jobs;

UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';

COMMIT;

