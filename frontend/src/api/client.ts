import axios from "axios";
import { useAuthStore } from "../stores/authStore";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api";

export const apiClient = axios.create({
  baseURL: API_BASE,
  headers: { "Content-Type": "application/json" },
});

apiClient.interceptors.request.use((config) => {
  const token = useAuthStore.getState().accessToken;
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

apiClient.interceptors.response.use(
  (res) => res,
  async (error) => {
    const original = error.config;
    if (error.response?.status !== 401 || original._retry) {
      return Promise.reject(error);
    }
    const refreshToken = useAuthStore.getState().refreshToken;
    if (!refreshToken) {
      useAuthStore.getState().logout();
      window.location.href = "/login";
      return Promise.reject(error);
    }
    original._retry = true;
    try {
      const { data } = await axios.post(`${API_BASE}/auth/token/refresh/`, {
        refresh: refreshToken,
      });
      const store = useAuthStore.getState();
      store.setTokens(data.access, refreshToken, store.user!);
      original.headers.Authorization = `Bearer ${data.access}`;
      return apiClient(original);
    } catch (e) {
      useAuthStore.getState().logout();
      window.location.href = "/login";
      return Promise.reject(e);
    }
  }
);

export const API_BASE_URL = API_BASE;
export default apiClient;
