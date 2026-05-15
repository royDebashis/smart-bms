from extensions import db
from datetime import datetime

class ActivityLog(db.Model):
    __tablename__ = 'activity_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    action = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=True)
    entity_type = db.Column(db.String(50), nullable=True)  # product, sale, user
    entity_id = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id])

    @staticmethod
    def log(action, description, entity_type=None, entity_id=None, user_id=None):
        entry = ActivityLog(
            action=action,
            description=description,
            entity_type=entity_type,
            entity_id=entity_id,
            user_id=user_id
        )
        db.session.add(entry)

    def __repr__(self):
        return f'<ActivityLog {self.action}>'
