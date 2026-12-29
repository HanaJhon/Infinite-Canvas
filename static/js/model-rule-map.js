/* 模型规则映射：provider.model_map[原模型名] 只用于匹配目标模型的参数规则，
   不改变界面展示、选中的模型名，也不改变发往上游的 model 字段。 */
(function(){
    function trim(value){
        return String(value == null ? '' : value).trim();
    }
    function providerObject(providerOrId){
        if(providerOrId && typeof providerOrId === 'object') return providerOrId;
        var id = trim(providerOrId);
        if(!id) return null;
        try {
            if(typeof apiProviderById === 'function'){
                var p = apiProviderById(id);
                if(p && p.id === id) return p;
            }
        } catch(e) {}
        try {
            if(typeof imageProviders === 'function'){
                var p2 = imageProviders().find(function(x){ return x && x.id === id; });
                if(p2) return p2;
            }
        } catch(e) {}
        try {
            if(typeof imageApiProviders === 'function'){
                var p3 = imageApiProviders().find(function(x){ return x && x.id === id; });
                if(p3) return p3;
            }
        } catch(e) {}
        try {
            if(typeof providerById === 'function'){
                var p4 = providerById(id);
                if(p4 && p4.id === id) return p4;
            }
        } catch(e) {}
        try {
            if(typeof apiProviders !== 'undefined' && Array.isArray(apiProviders)){
                var p5 = apiProviders.find(function(x){ return x && x.id === id; });
                if(p5) return p5;
            }
        } catch(e) {}
        return null;
    }
    function resolveModelRuleId(providerOrId, model){
        var original = trim(model);
        if(!original) return '';
        var provider = providerObject(providerOrId);
        if(!provider) return original;
        var map = provider.model_map;
        if(!map || typeof map !== 'object') return original;
        var target = Object.prototype.hasOwnProperty.call(map, original) ? trim(map[original]) : '';
        return target || original;
    }
    window.resolveModelRuleId = resolveModelRuleId;
    if(typeof module !== 'undefined' && module.exports) module.exports = {resolveModelRuleId: resolveModelRuleId};
})();
