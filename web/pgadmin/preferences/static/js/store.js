import {create} from 'zustand';
import getApiInstance from '../../../static/js/api_instance';
import url_for from 'sources/url_for';
import pgAdmin from 'sources/pgadmin';
import pgWindow from 'sources/window';

const usePreferences = create((set, get)=>({
  data: {},
  version: 0,
  isLoading: true,
  failed: false,
  getPreferences: (module, preference)=>{
    return _.find(
      get().data, {'module': module, 'name': preference}
    );
  },
  setPreference: (data)=> {
    // Update Preferences and then refresh cache.
    getApiInstance().put(url_for('preferences.update_pref'), data).then(()=> {
      preferenceChangeBroadcast.postMessage('refresh');
    });
  },
  getPreferencesForModule: function(module) {
    let preferences = {};
    _.forEach(
      _.filter(get().data, {'module': module}),
      (preference) => {
        preferences[preference.name] = preference.value;
      }
    );
    return preferences;
  },
  /* Get preference of an id, id is numeric */
  getPreferenceForId : function(id) {
    return _.find(get().data, {'id': id});
  },
  cache: async ()=>{
    try {
      const res = await getApiInstance().get(url_for('preferences.get_all'));
      set({data: res.data, version: (new Date()).getTime(), isLoading: false});
    } catch (error) {
      set({data: {}, version: (new Date()).getTime(), isLoading: false, failed: true});
      pgAdmin.Browser.notifier.pgRespErrorNotify(error);
    }
  }
}));

export default usePreferences;

// Setup two way broadcast channel
// This will help to sync preferences in iframes/tabs of Query tool, debugger, etc.
const preferenceChangeBroadcast = new BroadcastChannel('preference-change');

export function setupPreferenceBroadcast() {
  pgAdmin.Browser.getPreferencesVersion = ()=>usePreferences.getState().version;

  const broadcast = (state)=>{
    preferenceChangeBroadcast.postMessage({
      data: state.data,
      version: state.version,
    });
  };

  // broadcast when state changed.
  usePreferences.subscribe((state)=>{
    broadcast(state);
  });

  // if asked for sync from a tab then broadcast once.
  preferenceChangeBroadcast.onmessage = (ev)=>{
    if(ev.data == 'sync') {
      broadcast(usePreferences.getState());
    }
    if(ev.data == 'refresh') {
      usePreferences.getState().cache();
    }
  };
}

export function listenPreferenceBroadcast() {
  return new Promise((resolve)=>{
    preferenceChangeBroadcast.onmessage = (ev)=>{
      if(usePreferences.getState().version < ev.data.version) {
        usePreferences.setState(ev.data);
      }
      // The version stays 0 until the main window has loaded the preferences.
      // Any other main window answers too, but may have older ones.
      const {version} = usePreferences.getState();
      const expected = pgWindow.pgAdmin?.Browser?.getPreferencesVersion?.() ?? 0;
      if(version > 0 && version >= expected) {
        resolve();
      }
    };

    // initial sync
    preferenceChangeBroadcast.postMessage('sync');
  });
}
