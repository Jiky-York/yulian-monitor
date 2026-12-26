import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { api } from '../api/client';

interface AuthState {
    token: string | null;
    role: string | null;
    username: string | null;
    isAuthenticated: boolean;
    login: (username: string, password: string) => Promise<void>;
    register: (payload: { username: string; email: string; password: string }) => Promise<void>;
    logout: () => void;
}

export const useAuthStore = create<AuthState>()(
    persist(
        (set) => ({
            token: localStorage.getItem('access_token'),
            role: null,
            username: null,
            isAuthenticated: !!localStorage.getItem('access_token'),

            login: async (username, password) => {
                const { data } = await api.login({ username, password });
                localStorage.setItem('access_token', data.access_token);
                localStorage.setItem('refresh_token', data.refresh_token);
                set({
                    token: data.access_token,
                    role: data.role,
                    username,
                    isAuthenticated: true,
                });
            },

            register: async ({ username, email, password }) => {
                const { data } = await api.register({ username, email, password });
                localStorage.setItem('access_token', data.access_token);
                localStorage.setItem('refresh_token', data.refresh_token);
                set({
                    token: data.access_token,
                    role: data.role,
                    username,
                    isAuthenticated: true,
                });
            },

            logout: () => {
                localStorage.removeItem('access_token');
                localStorage.removeItem('refresh_token');
                set({ token: null, role: null, username: null, isAuthenticated: false });
            },
        }),
        {
            name: 'auth-storage',
            partialize: (state) => ({
                token: state.token,
                role: state.role,
                username: state.username,
                isAuthenticated: state.isAuthenticated,
            }),
        }
    )
);
