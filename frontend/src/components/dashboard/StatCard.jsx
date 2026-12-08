import React from 'react';
import { Icon } from '../Icons';

export default function StatCard({ icon, color = 'blue', label, value, subtext, onClick, active = false }) {
  const Tag = onClick ? 'button' : 'article';
  return (
    <Tag
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      className={`stat-card ${onClick ? 'clickable' : ''} ${active ? 'active' : ''}`}
    >
      <div className={`stat-icon ${color}`}>
        <Icon name={icon} />
      </div>
      <div className="stat-info">
        <p>{label}</p>
        <strong>{value}</strong>
        {subtext && <small>{subtext}</small>}
      </div>
    </Tag>
  );
}
