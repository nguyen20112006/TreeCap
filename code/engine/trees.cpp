// TreeCap research artifact
// Reserved-layer routing benchmarks
// Enumerate pruned terminal trees by attaching the next terminal with one simple path.
#include <algorithm>
#include <cstdio>
#include <vector>
#include <set>
using namespace std;

struct Grow {
    int width, height, cap;
    vector<int> pins, line, inTree, seen, wall, path, cells;
    vector<vector<int>> adj;
    set<pair<int,vector<int>>> patterns;

    // Counting disconnected required free runs is a lower bound even if a later
    // route has two components on the same unobstructed row or column.
    int missing(const vector<int>& walk) {
        set<int> need;
        for(int u:pins) need.insert(line[u]);
        for(int u:cells) need.erase(line[u]);
        for(int u:walk) need.erase(line[u]);
        return int(need.size());
    }
    void extend(int cost) {
        int pin=-1;
        for(int u:pins) if(!inTree[u]) {pin=u;break;}
        if(pin<0) {
            auto footprint=cells;
            sort(footprint.begin(),footprint.end());
            patterns.insert({cost,footprint});
            return;
        }
        vector<int> walk{pin};
        vector<char> onWalk(adj.size(),0);
        onWalk[pin]=1;
        step(cost,pin,walk,onWalk);
    }
    void step(int cost,int u,vector<int>& walk,vector<char>& onWalk) {
        if(cost>cap) return;
        if(inTree[u]) {
            for(int v:walk) if(v!=u) {inTree[v]=1; cells.push_back(v);}
            extend(cost);
            for(auto it=walk.rbegin();it!=walk.rend();++it) if(*it!=u) {
                inTree[*it]=0; cells.pop_back();
            }
            return;
        }
        // The unfinished path must join the tree as well as reach the missing runs.
        if(cost+missing(walk)>cap) return;
        for(int v:adj[u]) if(!onWalk[v]) {
            int add=(u%2!=v%2);
            if(cost+add>cap) continue;
            walk.push_back(v);onWalk[v]=1;
            step(cost+add,v,walk,onWalk);
            onWalk[v]=0;walk.pop_back();
        }
    }
    void solve() {
        int count=2*width*height;
        adj.resize(count);line.assign(count,-1);inTree.assign(count,0);
        for(int u=0;u<count;u++) if(!wall[u]) {
            int i=u/2,x=i%width,y=i/width;
            int delta=u%2?2*width:2;
            int pos=u%2?y:x,lim=u%2?height:width;
            if(pos && !wall[u-delta]) {adj[u].push_back(u-delta);line[u]=line[u-delta];}
            else line[u]=u;
            if(pos+1<lim && !wall[u+delta]) adj[u].push_back(u+delta);
            if(!wall[u^1]) adj[u].push_back(u^1);
        }
        inTree[pins[0]]=1;cells={pins[0]};extend(0);
        printf("%zu\n",patterns.size());
        for(auto& p:patterns) {
            printf("%d",p.first);
            for(int u:p.second) printf(" %d",u);
            puts("");
        }
    }
};
int main(){
    int w,h,cap,nt,nb;
    while(scanf("%d%d%d%d%d",&w,&h,&cap,&nt,&nb)==5) {
        Grow g;g.width=w;g.height=h;g.cap=cap;g.wall.assign(2*w*h,0);
        for(int i=0,u;i<nt;i++){if(scanf("%d",&u)!=1)return 2;g.pins.push_back(u);}
        for(int i=0,u;i<nb;i++){if(scanf("%d",&u)!=1)return 2;g.wall[u]=1;}
        g.solve();fflush(stdout);
    }
}
