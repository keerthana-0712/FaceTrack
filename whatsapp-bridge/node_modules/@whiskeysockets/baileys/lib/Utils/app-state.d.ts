import { proto } from 'protococktail';
import type { ChatMutation, LTHashState, WAPatchName } from '../Types/index.js';
import { type ChatMutationMap } from './chat-utils.js';
type FetchKeys = (ids: string[]) => Promise<Record<string, proto.Message.IAppStateSyncKeyData>>;
type AppStatePage = {
    snapshot?: proto.ISyncdSnapshot;
    patches: proto.ISyncdPatch[];
};
export declare const applyAppStatePage: (name: WAPatchName, page: AppStatePage, initial: LTHashState, getKeys: FetchKeys, options: RequestInit, host: string | undefined, verification: {
    patch: boolean;
    snapshot: boolean;
}, minimumVersion?: number) => Promise<{
    state: {
        indexValueMap: {
            [indexMacBase64: string]: {
                valueMac: Uint8Array | Buffer;
            };
        };
        chatAssignments?: {
            complete: boolean;
            agents: Omit<import("../index.js").BusinessAgent, "isMe">[];
            chats: Record<string, string>;
        };
        version: number;
        hash: Buffer;
    };
    mutations: ChatMutationMap;
    assignments: ChatMutation[];
    historicalAssignments: number;
}>;
export {};
