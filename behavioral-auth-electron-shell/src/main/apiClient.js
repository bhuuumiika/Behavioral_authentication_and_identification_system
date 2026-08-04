'use strict';

/**
 * Wraps every backend endpoint the shell calls. Every request carries the
 * X-Internal-Api-Key header the backend's require_internal_api_key
 * dependency checks (see app/api/deps.py) — without it every call gets a
 * 401, including /api/health being the one deliberate exception.
 */
const axios = require('axios');

class ApiClient {
  constructor(baseUrl, apiKey) {
    this.http = axios.create({
      baseURL: baseUrl,
      timeout: 10_000,
      headers: apiKey ? { 'X-Internal-Api-Key': apiKey } : {},
    });
  }

  async health() {
    const { data } = await this.http.get('/api/health');
    return data;
  }

  // ---- Users ----
  async createUser(username) {
    const { data } = await this.http.post('/api/users', { username });
    return data; // UserResponse
  }

  async findUserByUsername(username) {
    const { data } = await this.http.get('/api/users');
    return data.find((u) => u.username === username) || null;
  }

  // ---- Enrollment ----
  async startEnrollment(userId, modality, targetSampleCount) {
    const { data } = await this.http.post('/api/enrollment/start', {
      user_id: userId,
      modality,
      target_sample_count: targetSampleCount ?? null,
    });
    return data; // EnrollmentStartResponse
  }

  async ingestEnrollmentEvents(userId, sessionId, modality, events, windowEnd) {
    const { data } = await this.http.post('/api/enrollment/events', {
      user_id: userId,
      session_id: sessionId,
      modality,
      events,
      window_end: windowEnd,
    });
    return data; // EnrollmentIngestResponse
  }

  async getEnrollmentStatus(userId) {
    const { data } = await this.http.get(`/api/enrollment/status/${userId}`);
    return data; // EnrollmentStatusResponse
  }

  // ---- Continuous authentication ----
  async authTick(userId, sessionId, events, windowEnd) {
    const { data } = await this.http.post('/api/auth/tick', {
      user_id: userId,
      session_id: sessionId,
      events,
      window_end: windowEnd,
    });
    return data; // AuthTickResponse
  }

  async getCurrentAuthState(userId) {
    const { data } = await this.http.get(`/api/auth/current/${userId}`);
    return data; // AuthenticationLogResponse
  }
}

module.exports = { ApiClient };
