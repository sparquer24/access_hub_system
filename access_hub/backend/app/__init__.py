from flask import Flask, app, send_from_directory, jsonify, request
from .config import Config
from .extensions import db, migrate, bcrypt, socketio, jwt, cache
from flask_cors import CORS
from flasgger import Swagger
import os
from sqlalchemy import text

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    # CORS: only configured browser origins (CORS_ORIGINS); see utils/security_config.py
    from flask_cors import CORS
    from .utils.security_config import allowed_origins, check_secrets
    origins = allowed_origins()
    CORS(app, resources={r"/api/.*": {"origins": origins}}, supports_credentials=True)
    app.logger.info(f"CORS origins: {origins}")
    check_secrets(app, app.config.get("ENVIRONMENT", "dev"))

    # Set security headers after each request
    @app.after_request
    def after_request(response):
        response.headers["Referrer-Policy"] = "no-referrer-when-downgrade"
        return response

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    bcrypt.init_app(app)
    jwt.init_app(app)
    cache.init_app(app)
    
    # Initialize Swagger
    swagger_config = {
        "headers": [],
        "specs": [
            {
                "endpoint": "apispec",
                "route": "/apispec.json",
                "rule_filter": lambda rule: True,
                "model_filter": lambda tag: True,
            }
            ,
            {
                "endpoint": "autospec",
                "route": "/api/docs/swagger2.json",
                "rule_filter": lambda rule: True,
                "model_filter": lambda tag: True,
            }
        ],
        "static_url_path": "/flasgger_static",
        "swagger_ui": True,
        "specs_route": "/api/docs/",
    }
    
    # Use SWAGGER_HOST for Swagger config
    swagger_host_domain = app.config.get("SWAGGER_HOST", "accesshub.sparquer.ai")
    if "://" in swagger_host_domain:
        _, swagger_host_domain = swagger_host_domain.split("://", 1)
    # Swagger UI calls the first scheme: https on a real domain (nginx redirects http,
    # which breaks POST), http for local hosts.
    _swagger_local = swagger_host_domain.split(":")[0] in ("localhost", "127.0.0.1")
    swagger_schemes = ["http", "https"] if _swagger_local else ["https", "http"]

    swagger_template = {
        "swagger": "2.0",
        "info": {
            "title": "VMS API Documentation",
            "description": "Visitor Management System - Comprehensive API Documentation",
            "version": "2.0.0",
            "contact": {
                "name": "VMS Development Team",
                "email": "support@vms.com"
            }
        },
        "host": swagger_host_domain,
        "basePath": "/",
        "schemes": swagger_schemes,
        "securityDefinitions": {
            "Bearer": {
                "type": "apiKey",
                "name": "Authorization",
                "in": "header",
                "description": "JWT Authorization header using the Bearer scheme. Example: 'Bearer {token}'"
            },
            "SessionCookie": {
                "type": "apiKey",
                "name": "session",
                "in": "cookie",
                "description": "Session-based authentication via cookies"
            }
        },
        "security": [
            {"Bearer": []},
            {"SessionCookie": []}
        ],
        "definitions": {
            "Error": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "example": "error"
                    },
                    "message": {
                        "type": "string",
                        "example": "An error occurred"
                    },
                    "errors": {
                        "type": "object",
                        "description": "Additional error details"
                    }
                }
            },
            "Success": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "example": "success"
                    },
                    "message": {
                        "type": "string",
                        "example": "Operation successful"
                    },
                    "data": {
                        "type": "object",
                        "description": "Response data"
                    }
                }
            },
            "User": {
                "type": "object",
                "properties": {
                    "id": {
                        "type": "string",
                        "example": "uuid-here"
                    },
                    "email": {
                        "type": "string",
                        "example": "user@vms.com"
                    },
                    "username": {
                        "type": "string",
                        "example": "username"
                    },
                    "role": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "name": {"type": "string", "example": "Employee"}
                        }
                    },
                    "organization_id": {
                        "type": "string",
                        "nullable": True
                    },
                    "is_active": {
                        "type": "boolean",
                        "example": True
                    }
                }
            }
        },
        "tags": [
            {
                "name": "Authentication",
                "description": "User authentication and authorization endpoints"
            },
            {
                "name": "Statistics",
                "description": "Dashboard statistics and analytics endpoints"
            },
            {
                "name": "Users",
                "description": "User management endpoints"
            },
            {
                "name": "Organizations",
                "description": "Organization management endpoints"
            },
            {
                "name": "Locations",
                "description": "Location management endpoints"
            },
            {
                "name": "Departments",
                "description": "Department management endpoints"
            },
            {
                "name": "Shifts",
                "description": "Shift management endpoints"
            },
            {
                "name": "Employees",
                "description": "Employee management endpoints"
            },
            {
                "name": "Cameras",
                "description": "Camera management endpoints"
            },
            {
                "name": "Attendance",
                "description": "Attendance tracking endpoints"
            },
            {
                "name": "Leave Requests",
                "description": "Leave request management endpoints"
            },
            {
                "name": "Attendance Change Requests",
                "description": "Attendance correction and change request management endpoints"
            },
            {
                "name": "Roles",
                "description": "Role-based access control (RBAC) management endpoints"
            },
            {
                "name": "Audit Logs",
                "description": "System audit trail and activity tracking endpoints"
            },
            {
                "name": "Visitors",
                "description": "Visitor management endpoints (legacy)"
            },
            {
                "name": "Health",
                "description": "System health check endpoints"
            },
            {
                "name": "Face Recognition",
                "description": "Face detection and enrollment endpoints for employee verification"
            },
            {
                "name": "LPR (License Plate Recognition)",
                "description": "Vehicle tracking and access control endpoints"
            },
            {
                "name": "Subscriptions",
                "description": "Subscription and feature access management endpoints"
            },
            {
                "name": "Manager",
                "description": "Manager-specific endpoints for team management and reporting"
            },
            {
                "name": "Images",
                "description": "Image storage and retrieval endpoints"
            }
        ],
        "responses": {
            "UnauthorizedError": {
                "description": "Authentication required or token invalid/expired",
                "schema": {"$ref": "#/definitions/Error"},
                "examples": {
                    "application/json": {
                        "success": False,
                        "message": "Unauthorized"
                    }
                }
            },
            "ForbiddenError": {
                "description": "Insufficient permissions",
                "schema": {"$ref": "#/definitions/Error"},
                "examples": {
                    "application/json": {
                        "success": False,
                        "message": "Forbidden"
                    }
                }
            },
            "NotFoundError": {
                "description": "Resource not found",
                "schema": {"$ref": "#/definitions/Error"},
                "examples": {
                    "application/json": {
                        "success": False,
                        "message": "Resource not found"
                    }
                }
            },
            "ConflictError": {
                "description": "Resource conflict (e.g., duplicate entry)",
                "schema": {"$ref": "#/definitions/Error"},
                "examples": {
                    "application/json": {
                        "success": False,
                        "message": "Resource already exists"
                    }
                }
            },
            "BadRequestError": {
                "description": "Invalid request data",
                "schema": {"$ref": "#/definitions/Error"},
                "examples": {
                    "application/json": {
                        "success": False,
                        "message": "Missing required fields"
                    }
                }
            },
            "InternalServerError": {
                "description": "Internal server error",
                "schema": {"$ref": "#/definitions/Error"},
                "examples": {
                    "application/json": {
                        "success": False,
                        "message": "Internal server error"
                    }
                }
            }
        }
    }
    
    Swagger(app, config=swagger_config, template=swagger_template)

    # Log swagger URLs for developers to easily open docs from console
    try:
        host = app.config.get("SWAGGER_HOST", "localhost:5001")
        if not str(host).startswith("http"):
            host = f"http://{host}"
        swagger_url = f"{host.rstrip('/')}/api/docs/"
        app.logger.info(f"Swagger UI available at: {swagger_url} (spec: /apispec.json)")
    except Exception:
        # Never fail app startup due to logging
        pass

    # Import models to ensure they're registered with SQLAlchemy
    with app.app_context():
        # Import new models package (app/models/)
        from . import models

        # Legacy models are exposed by the package initializer when needed.
        # Avoid loading the legacy `app/models.py` here to prevent double
        # registration of the same table names with SQLAlchemy.

    # Register error handlers
    register_error_handlers(app)

    # Register legacy API routes (v1 - for backward compatibility)
    from .api.legacy.auth import bp as auth_legacy_bp
    app.register_blueprint(auth_legacy_bp)

    from .api.legacy.users import bp as users_legacy_bp
    app.register_blueprint(users_legacy_bp)

    # Register new API v2 blueprints
    from .api.auth.routes import bp as auth_v2_bp
    app.register_blueprint(auth_v2_bp)
    
    from .api.organizations.routes import bp as organizations_v2_bp
    app.register_blueprint(organizations_v2_bp)
    
    from .api.locations.routes import bp as locations_v2_bp
    app.register_blueprint(locations_v2_bp)
    
    from .api.departments.routes import bp as departments_v2_bp
    app.register_blueprint(departments_v2_bp)
    
    from .api.shifts.routes import bp as shifts_v2_bp
    app.register_blueprint(shifts_v2_bp)

    from .api.holidays.routes import bp as holidays_v2_bp
    app.register_blueprint(holidays_v2_bp)

    from .api.notifications.routes import bp as notifications_v2_bp
    app.register_blueprint(notifications_v2_bp)
    
    from .api.employees.routes import bp as employees_v2_bp
    app.register_blueprint(employees_v2_bp)

    from .api.onboarding import bp as onboarding_bp
    app.register_blueprint(onboarding_bp)

    # Register legacy employee blueprint (singular) which exposes
    # endpoints like /api/employee/profile and attendance helper routes.
    try:
        from .api.employee.routes import bp as employee_bp
        app.register_blueprint(employee_bp)
    except Exception as _err:
        # Do not fail startup for optional legacy routes; log and continue
        try:
            app.logger.warning(f"Employee blueprint not registered: {_err}")
        except Exception:
            pass
    
    from .api.cameras.routes import bp as cameras_v2_bp
    app.register_blueprint(cameras_v2_bp)
    
    from .api.attendance.routes import bp as attendance_v2_bp
    app.register_blueprint(attendance_v2_bp)
    
    from .api.leaves.routes import bp as leaves_v2_bp
    app.register_blueprint(leaves_v2_bp)
    
    from .api.attendance_change_requests.routes import bp as attendance_change_requests_bp
    app.register_blueprint(attendance_change_requests_bp)
    
    from .api.roles.routes import bp as roles_v2_bp
    app.register_blueprint(roles_v2_bp)

    # Face enrollment endpoint for both employees and visitors
    from .api.embedding_gen.routes import face_enroll_bp
    app.register_blueprint(face_enroll_bp)
    
    from .api.manager.routes import bp as manager_v2_bp, bp_legacy as manager_legacy_bp
    app.register_blueprint(manager_v2_bp)
    app.register_blueprint(manager_legacy_bp)
    
    from .api.audit.routes import bp as audit_v2_bp
    app.register_blueprint(audit_v2_bp)
    
    from .api.stats.routes import bp as stats_bp
    app.register_blueprint(stats_bp)
    
    from .api.users.routes import bp as users_v2_bp
    app.register_blueprint(users_v2_bp)
    
    try:
        from .api.visitors.routes import bp as visitors_v2_bp
        app.register_blueprint(visitors_v2_bp)
    except Exception as _err:
        try:
            app.logger.warning(f"Visitors V2 blueprint not registered: {_err}")
        except Exception:
            pass
    
    try:
        from .api.images.routes import bp as images_v2_bp
        app.register_blueprint(images_v2_bp)
    except Exception as _err:
        try:
            app.logger.warning(f"Images V2 blueprint not registered: {_err}")
        except Exception:
            pass
    
    from .api.subscriptions.routes import bp as subscriptions_bp
    app.register_blueprint(subscriptions_bp)

    from .api.reports.routes import bp as reports_bp
    app.register_blueprint(reports_bp)

    from .api.internal.routes import bp as internal_bp
    app.register_blueprint(internal_bp)

    from .api.lpr import bp as lpr_bp
    app.register_blueprint(lpr_bp, url_prefix='/api/v2/organizations')

    from .api.kiosk import bp as kiosk_bp
    app.register_blueprint(kiosk_bp)

    # Unified floor log (employees, visitors, unrecognised people)
    from .api.floor_logs import bp as floor_logs_bp
    app.register_blueprint(floor_logs_bp)

    # Access rules: zones, permissions, watchlist, visit access, emergency override
    from .api.access_rules import bp as access_rules_bp
    app.register_blueprint(access_rules_bp)

    # Event Management (independent of Visitor Management)
    from .api.event_management import admin_bp as events_admin_bp, public_bp as events_public_bp
    app.register_blueprint(events_admin_bp, url_prefix='/api/v2/organizations')
    app.register_blueprint(events_public_bp, url_prefix='/api/v2/public')

    # Entrances: per-camera direction configuration and direction-based attendance
    from .api.entrances import bp as entrances_bp
    app.register_blueprint(entrances_bp, url_prefix='/api/v2/organizations')

    # Organization modules: refuse a module's endpoints when the organization
    # hasn't enabled it (app/utils/modules.py)
    _register_module_guards(app)

    # Register documentation routes
    from .utils.documentation import create_documentation_routes
    create_documentation_routes(app)
    
    # Setup logging and performance monitoring
    from .utils.logging_config import setup_logging
    from .utils.performance import setup_request_monitoring
    from .utils.errors import register_error_handlers as register_enhanced_error_handlers
    
    
    # Initialize logging
    log_level = app.config.get('LOG_LEVEL', 'INFO')
    setup_logging(app, log_level)
    
    # Setup performance monitoring
    setup_request_monitoring(app)
    
    # Register enhanced error handlers
    register_enhanced_error_handlers(app)

    app.config["UPLOAD_FOLDER"] = os.getenv("UPLOAD_FOLDER", os.path.join(os.getcwd(), "uploads"))
    app.config["ALLOWED_IMAGE_EXTS"] = {"jpg", "jpeg", "png"}

    # Ensure upload folder exists
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    @app.get("/uploads/<path:relpath>")
    def serve_upload(relpath):
        return send_from_directory(app.config["UPLOAD_FOLDER"], relpath)

    @app.get("/api/health")
    def health_check():
        """
        System health check
        ---
        tags:
          - Health
        responses:
          200:
            description: System is healthy
            schema:
              type: object
              properties:
                status:
                  type: string
                  example: "healthy"
                version:
                  type: string
                  example: "2.0"
        """
        return jsonify({"status": "healthy", "version": "2.0"}), 200

    @app.get("/")
    def root_ok():
        return jsonify({"status": "ok"}), 200

    @app.get("/api/ready")
    def readiness_check():
        try:
            # Query to count tables in the 'public' schema, which is standard for user tables.
            query = text("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'")
            result = db.session.execute(query)
            # .scalar_one() fetches the first column of the first row and ensures there is exactly one result.
            table_count = result.scalar_one()
            return jsonify({
                "status": "ready",
                "database_connection": "ok",
                "public_table_count": table_count
            }), 200
        except Exception as e:
            app.logger.error(f"Readiness check failed: {e}")
            return jsonify({"status": "unavailable", "error": str(e)}), 503



    # Initialize SocketIO with the app
    from .events.alerts import (
        handle_connect, 
        handle_disconnect, 
        handle_join_organization, 
        handle_leave_organization,
        handle_subscribe_alerts
    )
    
    # Register event handlers
    from .utils.security_config import is_origin_allowed
    # python-engineio accepts a callable here (base_server.py checks callable());
    # Flask-SocketIO's type hints only list str | list[str].
    # With several workers (BACKEND_WORKERS > 1) events go through a Redis queue so a client on any
    # worker receives them (utils/scaling.py); with one worker there is no queue.
    from .utils.scaling import socketio_queue_url
    socketio.init_app(
        app, cors_allowed_origins=is_origin_allowed,  # pyright: ignore[reportArgumentType]
        message_queue=socketio_queue_url(),
    )
    
    # Import and register event handlers
    from . import events
    events_bp = events.bp

    # Bridge Postgres row changes to websocket events (alerts + visitor movement logs)
    from .events.db_realtime import setup_db_realtime_bridge
    setup_db_realtime_bridge(app)

    # Notify when a camera stops sending video (off with CAMERA_HEALTH_SWEEP_SECONDS=0)
    from .services.camera_health_service import start_camera_health_monitor
    start_camera_health_monitor(app)

    # Backup check of online event payments with Razorpay (off with EVENT_PAYMENT_SYNC_SECONDS=0)
    from .services.event_payment_reconciler import start_event_payment_reconciler
    start_event_payment_reconciler(app)

    # Delete onboarding documents, drafts and face photos that are no longer needed
    from .services.onboarding_retention import start_onboarding_retention
    start_onboarding_retention(app)

    # Turn entrance crossings into attendance once their hold period ends (off with ENTRANCE_FINALIZE_SECONDS=0)
    from .services.entrance_service import start_crossing_finalizer
    start_crossing_finalizer(app)

    return app


# Blueprint -> (modules, any of which allows it; per-endpoint overrides; methods checked).
# Blueprints not listed belong to no single module (organizations, employees,
# departments, locations, cameras, ...) and are always available.
_MODULE_GUARDS = {
    'Visitors': {
        'modules': ('visitor_management',),
        # Alerts and the floor log also serve Access Control (and the log, attendance)
        'endpoints': {
            'get_alerts': ('visitor_management', 'access_control'),
            'acknowledge_alert': ('visitor_management', 'access_control'),
            'get_logs': ('visitor_management', 'access_control', 'employee_attendance'),
        },
    },
    'lpr_bp': {'modules': ('lpr_integration',)},
    'event_management': {'modules': ('event_management',)},
    'attendance_api': {'modules': ('employee_attendance',)},
    'leaves_api': {'modules': ('employee_attendance',)},
    'attendance_change_requests_api': {'modules': ('employee_attendance',)},
    # Shift and holiday lists are read by the employee form in every organization
    'shifts_api': {'modules': ('employee_attendance',), 'methods': ('POST', 'PUT', 'PATCH', 'DELETE')},
    'holidays_api': {'modules': ('employee_attendance',), 'methods': ('POST', 'PUT', 'PATCH', 'DELETE')},
}


def _register_module_guards(app):
    """
    Refuse a module's endpoints (403 MODULE_DISABLED) for an organization that
    hasn't enabled the module. Only checked for signed-in callers who may access
    that organization; everyone else gets the route's own 401/403.
    """
    from flask import request, jsonify
    from .utils import modules as mod
    from .utils.exceptions import ForbiddenError
    from .utils.helpers import get_current_user, assert_org_access
    from .middleware.org_admin import bind_admin_scope

    @jwt.token_verification_loader
    def _active_session(header, claims):
        from .models import User
        user = db.session.get(User, claims['sub'])
        bind_admin_scope(user)
        org_id = (user.organization_id if user else None) or claims.get('organization_id')
        return not org_id or mod.active_org_id(org_id)

    @jwt.token_verification_failed_loader
    def _inactive_session(header, claims):
        return jsonify(success=False, message='Organization is inactive',
                       error_code='ORGANIZATION_DISABLED', session_blocked=claims is not None), 403

    @app.before_request
    def _require_active_target():
        if request.method == 'OPTIONS' or not request.blueprint or request.blueprint == 'internal':
            return None
        # Keep the organization itself accessible for reactivation by a super admin.
        if request.endpoint in ('organizations_api.get_organization', 'organizations_api.update_organization',
                                'organizations_api.delete_organization'):
            return None
        org_id = mod.request_organization_id(include_caller=False)
        if org_id:
            from .models import Organization
            organization = db.session.get(Organization, str(org_id))
            if organization and not mod.organization_active(organization):
                # A disabled caller needs the session-level response even when
                # the target is explicit, so the browser can clear its session.
                if request.headers.get('Authorization'):
                    from flask_jwt_extended import verify_jwt_in_request
                    verify_jwt_in_request(optional=True, verify_type=False)
                return _inactive_session(None, None)

    @app.before_request
    def _require_org_modules():
        guard = _MODULE_GUARDS.get(request.blueprint or '')
        if not guard or request.method == 'OPTIONS':
            return None
        if guard.get('methods') and request.method not in guard['methods']:
            return None
        if not get_current_user():
            return None
        endpoint = (request.endpoint or '').rsplit('.', 1)[-1]
        keys = guard.get('endpoints', {}).get(endpoint, guard['modules'])
        org_id = mod.request_organization_id()
        if not org_id:
            return None
        try:
            assert_org_access(org_id)
        except ForbiddenError:
            return None
        if mod.has_module(org_id, *keys):
            return None
        return jsonify({
            'success': False,
            'message': mod.module_disabled_message(keys),
            'error_code': 'MODULE_DISABLED',
            'modules_required': list(keys),
        }), 403


def register_error_handlers(app):
    """Register global error handlers"""
    from .utils.exceptions import APIException
    
    @app.errorhandler(APIException)
    def handle_api_exception(error):
        response = jsonify(error.to_dict())
        response.status_code = error.status_code
        return response
    
    @app.errorhandler(404)
    def not_found(error):
        return jsonify({
            "success": False,
            "message": "Resource not found"
        }), 404
    
    @app.errorhandler(500)
    def internal_error(error):
        db.session.rollback()
        return jsonify({
            "success": False,
            "message": "Internal server error"
        }), 500
